"""Integration layer for official Swiggy Food MCP capabilities.

When official Swiggy Food MCP endpoint and credentials are configured via environment
variables (SWIGGY_MCP_ENDPOINT, SWIGGY_MCP_API_KEY), this adapter forwards supported
requests to the configured MCP server. Otherwise, it clearly reports unconfigured status
and keeps local community/sample data strictly separate without fabricating Swiggy responses.
"""

from typing import Any
import requests
from flask import current_app


class SwiggyMCPService:
    """Adapter for official Swiggy Food MCP integration."""

    @staticmethod
    def _credentials() -> tuple[str, str]:
        endpoint = current_app.config.get("SWIGGY_MCP_ENDPOINT", "").strip()
        api_key = current_app.config.get("SWIGGY_MCP_API_KEY", "").strip()
        return endpoint, api_key

    @classmethod
    def is_configured(cls) -> bool:
        endpoint, api_key = cls._credentials()
        return bool(endpoint and api_key)

    @classmethod
    def get_status(cls) -> dict[str, Any]:
        configured = cls.is_configured()
        return {
            "configured": configured,
            "mode": "Swiggy Food MCP Connected" if configured else "Local Prototype Mode",
            "message": (
                "Official Swiggy Food MCP credentials are configured."
                if configured
                else "Swiggy Food MCP credentials are not configured. "
                "Live Swiggy restaurant search and real order placement are disabled; "
                "using clearly labelled local community and sample campus listings."
            ),
        }

    @classmethod
    def _call_mcp(cls, method: str, params: dict[str, Any]) -> dict[str, Any]:
        endpoint, api_key = cls._credentials()
        if not endpoint or not api_key:
            return {
                "ok": False,
                "configured": False,
                "error": "Swiggy Food MCP is not configured in this environment.",
                "data": None,
            }

        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = requests.post(endpoint, json=payload, headers=headers, timeout=8)
            resp.raise_for_status()
            body = resp.json()
            if "error" in body:
                return {
                    "ok": False,
                    "configured": True,
                    "error": str(body["error"]),
                    "data": None,
                }
            return {
                "ok": True,
                "configured": True,
                "error": None,
                "data": body.get("result"),
            }
        except requests.RequestException as exc:
            return {
                "ok": False,
                "configured": True,
                "error": f"Unable to reach configured Swiggy MCP server: {exc}",
                "data": None,
            }

    @classmethod
    def search_restaurants(cls, query: str, location: str = "") -> dict[str, Any]:
        if not cls.is_configured():
            return {
                "ok": False,
                "configured": False,
                "results": [],
                "message": "Swiggy Food MCP is not configured. Only local community and sample restaurants are displayed.",
            }
        res = cls._call_mcp("tools/call", {"name": "search_restaurants", "arguments": {"query": query, "location": location}})
        return {
            "ok": res["ok"],
            "configured": True,
            "results": res["data"] if res["ok"] and isinstance(res["data"], list) else [],
            "message": res["error"] or "Live Swiggy MCP results loaded.",
        }

    @classmethod
    def get_restaurant_menu(cls, external_restaurant_id: str) -> dict[str, Any]:
        if not cls.is_configured():
            return {"ok": False, "configured": False, "items": [], "message": "Swiggy MCP not configured."}
        res = cls._call_mcp("tools/call", {"name": "get_menu", "arguments": {"restaurant_id": external_restaurant_id}})
        return {
            "ok": res["ok"],
            "configured": True,
            "items": res["data"] if res["ok"] and isinstance(res["data"], list) else [],
            "message": res["error"] or "Menu retrieved via Swiggy MCP.",
        }

    @classmethod
    def place_confirmed_order(cls, group_id: int, order_payload: dict[str, Any], user_confirmed: bool) -> dict[str, Any]:
        """Execute supported MCP order operation ONLY after explicit user confirmation."""
        if not user_confirmed:
            return {"ok": False, "configured": cls.is_configured(), "message": "Explicit user confirmation required."}
        if not cls.is_configured():
            return {
                "ok": False,
                "configured": False,
                "message": "Swiggy MCP ordering is unavailable; recorded as Simulated Checkout.",
            }
        res = cls._call_mcp("tools/call", {"name": "place_order", "arguments": {"group_id": group_id, "order": order_payload}})
        return {
            "ok": res["ok"],
            "configured": True,
            "data": res["data"],
            "message": res["error"] or "Order submitted via Swiggy Food MCP.",
        }
