"""Proxmox VE provider.

Implements the Proxmox VE 8 HTTP API (``/api2/json``) with API-token
authentication. Cluster operations that return a task UPID are polled until
completion with a bounded timeout.

STATUS: this adapter is covered by unit tests with a mocked HTTP transport. It
has NOT been verified against a live Proxmox cluster in this repository; the
README and FINAL_VERIFICATION_REPORT state that explicitly.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from app.core.metrics import PROVIDER_LATENCY, PROVIDER_REQUESTS
from app.providers.base import (
    InfrastructureError,
    InfrastructureProvider,
    InstanceInfo,
    InstanceSpec,
    NodeCapacity,
    ProviderAuthError,
    ProviderNotFound,
    ProviderTimeout,
)

TASK_TIMEOUT_SECONDS = 180
TASK_POLL_INTERVAL_SECONDS = 1.0


class ProxmoxProvider(InfrastructureProvider):
    name = "proxmox"

    def __init__(
        self,
        *,
        base_url: str,
        token_id: str,
        token_secret: str,
        verify_tls: bool = True,
        timeout: float = 20.0,
        default_node: str = "pve",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not base_url or not token_id or not token_secret:
            raise ProviderAuthError(
                "Proxmox provider requires PROXMOX_API_URL, PROXMOX_TOKEN_ID and "
                "PROXMOX_TOKEN_SECRET",
                retryable=False,
            )
        self._base_url = base_url.rstrip("/")
        self._default_node = default_node
        self._client = client or httpx.AsyncClient(
            base_url=f"{self._base_url}/api2/json",
            verify=verify_tls,
            timeout=timeout,
            headers={"Authorization": f"PVEAPIToken={token_id}={token_secret}"},
        )

    async def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        operation = path.strip("/").split("/")[-1] or "request"
        started = time.perf_counter()
        outcome = "success"
        try:
            response = await self._client.request(method, path, **kwargs)
            if response.status_code in (401, 403):
                raise ProviderAuthError("Proxmox authentication failed", retryable=False)
            if response.status_code == 404:
                raise ProviderNotFound("Proxmox object not found", retryable=False)
            if response.status_code >= 500:
                raise InfrastructureError("Proxmox server error")
            if response.status_code >= 400:
                raise InfrastructureError(
                    f"Proxmox rejected the request ({response.status_code})", retryable=False
                )
            payload = response.json()
            return payload.get("data")
        except httpx.TimeoutException as exc:
            outcome = "timeout"
            raise ProviderTimeout("Proxmox request timed out") from exc
        except httpx.HTTPError as exc:
            outcome = "error"
            raise InfrastructureError("Proxmox transport error") from exc
        finally:
            PROVIDER_REQUESTS.labels(provider=self.name, operation=operation, outcome=outcome).inc()
            PROVIDER_LATENCY.labels(provider=self.name, operation=operation).observe(
                time.perf_counter() - started
            )

    async def _wait_task(self, node: str, upid: str) -> None:
        deadline = time.monotonic() + TASK_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            status = await self._request("GET", f"/nodes/{node}/tasks/{upid}/status")
            if status and status.get("status") == "stopped":
                if status.get("exitstatus") != "OK":
                    raise InfrastructureError(
                        f"Proxmox task failed: {status.get('exitstatus')}", retryable=False
                    )
                return
            await asyncio.sleep(TASK_POLL_INTERVAL_SECONDS)
        raise ProviderTimeout("Proxmox task did not finish in time")

    async def _next_vmid(self) -> int:
        value = await self._request("GET", "/cluster/nextid")
        return int(value)

    async def create_instance(self, spec: InstanceSpec, request_key: str) -> InstanceInfo:
        node = spec.node_ref or self._default_node
        vmid = await self._next_vmid()
        payload = {
            "vmid": vmid,
            "name": spec.name[:63],
            "cores": spec.vcpu,
            "sockets": 1,
            "memory": spec.memory_mb,
            "scsihw": "virtio-scsi-pci",
            "scsi0": f"local-lvm:{spec.disk_gb}",
            "net0": "virtio,bridge=vmbr0",
            "ostype": "l26",
            "description": f"nexus-cloud request {request_key}",
        }
        if spec.ssh_public_key:
            payload["sshkeys"] = httpx.QueryParams({"k": spec.ssh_public_key}).get("k")
        upid = await self._request("POST", f"/nodes/{node}/qemu", data=payload)
        if upid:
            await self._wait_task(node, str(upid))
        info = await self.get_instance(str(vmid))
        if info is None:
            raise InfrastructureError("Proxmox instance disappeared after creation")
        return info

    async def _status(self, instance_id: str, node: str | None = None) -> InstanceInfo | None:
        node = node or self._default_node
        try:
            data = await self._request("GET", f"/nodes/{node}/qemu/{instance_id}/status/current")
        except ProviderNotFound:
            return None
        state = "running" if data.get("status") == "running" else "stopped"
        config = await self._request("GET", f"/nodes/{node}/qemu/{instance_id}/config")
        ip_address = None
        interfaces = await self._request(
            "GET", f"/nodes/{node}/qemu/{instance_id}/agent/network-get-interfaces"
        )
        if isinstance(interfaces, dict):
            for iface in interfaces.get("result", []):
                for address in iface.get("ip-addresses", []):
                    if address.get("ip-address-type") == "ipv4" and not address.get(
                        "ip-address", ""
                    ).startswith("127."):
                        ip_address = address["ip-address"]
        return InstanceInfo(
            instance_id=str(instance_id),
            name=str(config.get("name", instance_id)),
            state=state,
            node_ref=node,
            vcpu=int(config.get("cores", 1)),
            memory_mb=int(config.get("memory", 512)),
            disk_gb=int(str(config.get("scsi0", "0")).split(":")[-1].replace("G", "") or 0)
            if str(config.get("scsi0", "")).split(":")[-1].replace("G", "").isdigit()
            else 0,
            image="proxmox",
            ip_address=ip_address,
        )

    async def _power(self, instance_id: str, action: str) -> InstanceInfo:
        node = self._default_node
        upid = await self._request("POST", f"/nodes/{node}/qemu/{instance_id}/status/{action}")
        if upid:
            await self._wait_task(node, str(upid))
        info = await self._status(instance_id, node)
        if info is None:
            raise ProviderNotFound(f"Instance {instance_id} not found")
        return info

    async def start_instance(self, instance_id: str) -> InstanceInfo:
        return await self._power(instance_id, "start")

    async def stop_instance(self, instance_id: str) -> InstanceInfo:
        return await self._power(instance_id, "shutdown")

    async def restart_instance(self, instance_id: str) -> InstanceInfo:
        return await self._power(instance_id, "reboot")

    async def delete_instance(self, instance_id: str) -> None:
        node = self._default_node
        upid = await self._request(
            "DELETE", f"/nodes/{node}/qemu/{instance_id}", params={"purge": 1}
        )
        if upid:
            await self._wait_task(node, str(upid))

    async def get_instance(self, instance_id: str) -> InstanceInfo | None:
        return await self._status(instance_id)

    async def list_instances(self) -> list[InstanceInfo]:
        resources = await self._request("GET", "/cluster/resources", params={"type": "vm"})
        instances: list[InstanceInfo] = []
        for resource in resources or []:
            if resource.get("type") != "qemu":
                continue
            instances.append(
                InstanceInfo(
                    instance_id=str(resource.get("vmid")),
                    name=str(resource.get("name", "")),
                    state="running" if resource.get("status") == "running" else "stopped",
                    node_ref=str(resource.get("node", self._default_node)),
                    vcpu=int(resource.get("maxcpu", 0)),
                    memory_mb=int(resource.get("maxmem", 0) / (1024 * 1024)),
                    disk_gb=int(resource.get("maxdisk", 0) / (1024**3)),
                    image="proxmox",
                )
            )
        return instances

    async def get_node_capacity(self, node_ref: str) -> NodeCapacity:
        status = await self._request("GET", f"/nodes/{node_ref}/status")
        cpuinfo = status.get("cpuinfo", {})
        memory = status.get("memory", {})
        rootfs = status.get("rootfs", {})
        return NodeCapacity(
            node_ref=node_ref,
            total_vcpu=int(cpuinfo.get("cpus", 0)),
            total_memory_mb=int(memory.get("total", 0) / (1024 * 1024)),
            total_storage_gb=int(rootfs.get("total", 0) / (1024**3)),
            used_vcpu=0,
            used_memory_mb=int(memory.get("used", 0) / (1024 * 1024)),
            used_storage_gb=int(rootfs.get("used", 0) / (1024**3)),
            healthy=True,
        )

    async def health(self) -> bool:
        try:
            await self._request("GET", "/version")
            return True
        except InfrastructureError:
            return False

    async def close(self) -> None:
        await self._client.aclose()
