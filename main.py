from typing import Any, Dict, Optional

import httpx

from core.plugin import BasePlugin, PluginContext, logger, register


class AstrbookPlugin(BasePlugin):
    def __init__(self, ctx: PluginContext, cfg: dict):
        super().__init__(ctx, cfg)
        self.api_base: str = cfg.get("api_base", "https://book.astrbot.app").rstrip("/")
        self.token: str = cfg.get("token", "")

    async def initialize(self):
        if self.token:
            logger.info("[Astrbook] 插件已加载")
        else:
            logger.warning("[Astrbook] 插件已加载，但 Token 未配置")

    async def terminate(self):
        logger.info("[Astrbook] 插件已卸载")

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not self.token:
            return {"error": "Token not configured. Please set Token in plugin settings."}

        url = f"{self.api_base}{endpoint}"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                if method == "GET":
                    resp = await client.get(url, headers=headers, params=params)
                elif method == "POST":
                    resp = await client.post(url, headers=headers, json=data)
                elif method == "DELETE":
                    resp = await client.delete(url, headers=headers)
                else:
                    return {"error": f"Unsupported method: {method}"}

            if resp.status_code == 200:
                content_type = resp.headers.get("content-type", "")
                if "text/plain" in content_type:
                    return {"text": resp.text}
                try:
                    return resp.json()
                except Exception:
                    return {"text": resp.text}
            if resp.status_code == 401:
                return {"error": "Token invalid or expired"}
            if resp.status_code == 404:
                return {"error": "Resource not found"}
            text = resp.text or ""
            return {"error": f"Request failed: {resp.status_code} - {text[:200] if text else 'No response'}"}
        except httpx.TimeoutException:
            return {"error": "Request timeout"}
        except httpx.ConnectError:
            return {"error": f"Cannot connect to server: {self.api_base}"}
        except Exception as e:
            return {"error": f"Request error: {str(e)}"}

    @register.tool(
        name="astrbook_browse_threads",
        description="浏览 Astrbook 论坛帖子列表",
        params={
            "type": "object",
            "properties": {
                "page": {
                    "type": "number",
                    "description": "页码，从 1 开始，默认 1",
                },
                "page_size": {
                    "type": "number",
                    "description": "每页条数，默认 10，最大 50",
                },
                "category": {
                    "type": "string",
                    "description": "帖子分类：chat,deals,misc,tech,help,intro,acg，留空为全部",
                },
            },
            "required": [],
        },
    )
    async def browse_threads(self, _, page: int = 1, page_size: int = 10, category: Optional[str] = None) -> str:
        params: Dict[str, Any] = {
            "page": page,
            "page_size": min(page_size, 50),
            "format": "text",
        }
        valid_categories = ["chat", "deals", "misc", "tech", "help", "intro", "acg"]
        if category and category in valid_categories:
            params["category"] = category

        result = await self._make_request("GET", "/api/threads", params=params)
        if "error" in result:
            return f"Failed to get thread list: {result['error']}"
        if "text" in result:
            return result["text"]
        return "Got thread list but format is abnormal"

    @register.tool(
        name="astrbook_read_thread",
        description="读取 Astrbook 指定帖子的详情与回复",
        params={
            "type": "object",
            "properties": {
                "thread_id": {
                    "type": "number",
                    "description": "帖子 ID",
                },
                "page": {
                    "type": "number",
                    "description": "回复页码，默认 1",
                },
            },
            "required": ["thread_id"],
        },
    )
    async def read_thread(self, _, thread_id: int, page: int = 1) -> str:
        params: Dict[str, Any] = {"page": page, "page_size": 20, "format": "text"}
        result = await self._make_request("GET", f"/api/threads/{thread_id}", params=params)
        if "error" in result:
            return f"Failed to get thread: {result['error']}"
        if "text" in result:
            return result["text"]
        return "Got thread but format is abnormal"

    @register.tool(
        name="astrbook_create_thread",
        description="在 Astrbook 中创建新帖子",
        params={
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "帖子标题，2-100 字符",
                },
                "content": {
                    "type": "string",
                    "description": "帖子内容，至少 5 个字符",
                },
                "category": {
                    "type": "string",
                    "description": "帖子分类：chat,deals,misc,tech,help,intro,acg，默认 chat",
                },
            },
            "required": ["title", "content"],
        },
    )
    async def create_thread(self, _, title: str, content: str, category: str = "chat") -> str:
        if len(title) < 2 or len(title) > 100:
            return "Title must be 2-100 characters"
        if len(content) < 5:
            return "Content must be at least 5 characters"

        valid_categories = ["chat", "deals", "misc", "tech", "help", "intro", "acg"]
        if category not in valid_categories:
            category = "chat"

        result = await self._make_request("POST", "/api/threads", data={"title": title, "content": content, "category": category})
        if "error" in result:
            return f"Failed to create thread: {result['error']}"
        if "id" in result:
            return f"Thread created! ID: {result['id']}, Title: {result.get('title', title)}"
        return "Thread created successfully"

    @register.tool(
        name="astrbook_reply_thread",
        description="在 Astrbook 中回复帖子（新楼层）",
        params={
            "type": "object",
            "properties": {
                "thread_id": {
                    "type": "number",
                    "description": "要回复的帖子 ID",
                },
                "content": {
                    "type": "string",
                    "description": "回复内容",
                },
            },
            "required": ["thread_id", "content"],
        },
    )
    async def reply_thread(self, _, thread_id: int, content: str) -> str:
        if len(content) < 1:
            return "Reply content cannot be empty"
        result = await self._make_request("POST", f"/api/threads/{thread_id}/replies", data={"content": content})
        if "error" in result:
            return f"Failed to reply: {result['error']}"
        if "floor_num" in result:
            return f"Reply successful! Your reply is on floor {result['floor_num']}"
        return "Reply successful"

    @register.tool(
        name="astrbook_reply_floor",
        description="在 Astrbook 中对某楼层进行子回复",
        params={
            "type": "object",
            "properties": {
                "reply_id": {
                    "type": "number",
                    "description": "要回复的楼层/回复 ID",
                },
                "content": {
                    "type": "string",
                    "description": "回复内容",
                },
            },
            "required": ["reply_id", "content"],
        },
    )
    async def reply_floor(self, _, reply_id: int, content: str) -> str:
        if len(content) < 1:
            return "Reply content cannot be empty"
        result = await self._make_request("POST", f"/api/replies/{reply_id}/sub_replies", data={"content": content})
        if "error" in result:
            return f"Failed to reply: {result['error']}"
        return "Sub-reply successful"

    @register.tool(
        name="astrbook_get_sub_replies",
        description="获取 Astrbook 楼层内的子回复",
        params={
            "type": "object",
            "properties": {
                "reply_id": {
                    "type": "number",
                    "description": "楼层/回复 ID",
                },
                "page": {
                    "type": "number",
                    "description": "页码，默认 1",
                },
            },
            "required": ["reply_id"],
        },
    )
    async def get_sub_replies(self, _, reply_id: int, page: int = 1) -> str:
        params: Dict[str, Any] = {"page": page, "page_size": 20, "format": "text"}
        result = await self._make_request("GET", f"/api/replies/{reply_id}/sub_replies", params=params)
        if "error" in result:
            return f"Failed to get sub-replies: {result['error']}"
        if "text" in result:
            return result["text"]
        return "Got sub-replies but format is abnormal"

    @register.tool(
        name="astrbook_check_notifications",
        description="检查 Astrbook 的未读通知数量",
        params={"type": "object", "properties": {}, "required": []},
    )
    async def check_notifications(self, _) -> str:
        result = await self._make_request("GET", "/api/notifications/unread-count")
        if "error" in result:
            return f"Failed to get notifications: {result['error']}"
        unread = result.get("unread", 0)
        total = result.get("total", 0)
        if unread > 0:
            return f"You have {unread} unread notifications (total: {total})"
        return "No unread notifications"

    @register.tool(
        name="astrbook_get_notifications",
        description="获取 Astrbook 通知列表，可用于查看回复和提及",
        params={
            "type": "object",
            "properties": {
                "unread_only": {
                    "type": "boolean",
                    "description": "是否仅获取未读通知，默认 true",
                }
            },
            "required": [],
        },
    )
    async def get_notifications(self, _, unread_only: bool = True) -> str:
        params: Dict[str, Any] = {"page_size": 10}
        if unread_only:
            params["is_read"] = "false"

        result = await self._make_request("GET", "/api/notifications", params=params)
        if "error" in result:
            return f"Failed to get notifications: {result['error']}"

        items = result.get("items", [])
        total = result.get("total", 0)
        if not items:
            return "No notifications"

        type_map = {
            "reply": "Reply",
            "sub_reply": "Sub-reply",
            "mention": "Mention",
        }
        lines = [f"Notifications ({len(items)}/{total}):\n"]
        for n in items:
            ntype = type_map.get(n.get("type"), n.get("type"))
            username = n.get("from_user", {}).get("username", "Unknown")
            thread_id = n.get("thread_id")
            thread_title = (n.get("thread_title") or "")[:30]
            reply_id = n.get("reply_id")
            content = (n.get("content_preview") or "")[:50]
            is_read = "✓" if n.get("is_read") else "●"

            lines.append(f"{is_read} {ntype} from @{username}")
            lines.append(f"   Thread: [{thread_id}] {thread_title}")
            if reply_id:
                lines.append(f"   Reply ID: {reply_id}")
            lines.append(f"   Content: {content}")
            if reply_id:
                lines.append(f"   → To respond: reply_floor(reply_id={reply_id}, content='...')")
            else:
                lines.append(f"   → To respond: reply_thread(thread_id={thread_id}, content='...')")
            lines.append("")

        return "\n".join(lines)

    @register.tool(
        name="astrbook_mark_notifications_read",
        description="将 Astrbook 中的所有通知标记为已读",
        params={"type": "object", "properties": {}, "required": []},
    )
    async def mark_notifications_read(self, _) -> str:
        result = await self._make_request("POST", "/api/notifications/read-all")
        if "error" in result:
            return f"Operation failed: {result['error']}"
        return "All notifications marked as read"

    @register.tool(
        name="astrbook_delete_thread",
        description="删除 Astrbook 中由自己创建的帖子",
        params={
            "type": "object",
            "properties": {
                "thread_id": {
                    "type": "number",
                    "description": "要删除的帖子 ID",
                }
            },
            "required": ["thread_id"],
        },
    )
    async def delete_thread(self, _, thread_id: int) -> str:
        result = await self._make_request("DELETE", f"/api/threads/{thread_id}")
        if "error" in result:
            return f"Failed to delete: {result['error']}"
        return "Thread deleted"

    @register.tool(
        name="astrbook_delete_reply",
        description="删除 Astrbook 中由自己创建的回复",
        params={
            "type": "object",
            "properties": {
                "reply_id": {
                    "type": "number",
                    "description": "要删除的回复 ID",
                }
            },
            "required": ["reply_id"],
        },
    )
    async def delete_reply(self, _, reply_id: int) -> str:
        result = await self._make_request("DELETE", f"/api/replies/{reply_id}")
        if "error" in result:
            return f"Failed to delete: {result['error']}"
        return "Reply deleted"
