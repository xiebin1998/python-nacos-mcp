import json
from html import escape
from urllib.parse import quote

from starlette.responses import HTMLResponse

_STYLE = """
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif;background:#f5f7fa;margin:0;display:flex;justify-content:center;align-items:center;min-height:100vh;color:#1f2937}
.card{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:34px 38px;width:400px;box-shadow:0 6px 24px rgba(0,0,0,.06);text-align:left}
.brand{font-size:13px;font-weight:600;color:#2563eb;letter-spacing:.04em;margin-bottom:18px}
h1{font-size:20px;margin:0 0 20px;font-weight:600}
label{display:block;font-size:14px;margin:14px 0 6px;color:#374151}
input{width:100%;box-sizing:border-box;padding:10px 12px;border:1px solid #d1d5db;border-radius:8px;font-size:15px}
button,.link-btn{display:block;width:100%;box-sizing:border-box;margin-top:14px;padding:11px 14px;border-radius:8px;border:1px solid #d1d5db;background:#fff;color:#1f2937;font-size:15px;text-align:center;text-decoration:none;cursor:pointer}
button{background:#2563eb;border-color:#2563eb;color:#fff}
button:hover{background:#1d4ed8}
.link-btn:hover{background:#f9fafb;border-color:#9ca3af}
.err{background:#fef2f2;border:1px solid #fecaca;color:#b91c1c;padding:10px 12px;border-radius:8px;font-size:14px;margin-bottom:12px}
.center{text-align:center}
.check{width:60px;height:60px;margin:4px auto 18px;border-radius:50%;background:#ecfdf5;color:#16a34a;display:flex;align-items:center;justify-content:center}
.center h1{margin:0 0 10px;font-size:22px}
.user{color:#374151;font-size:15px;margin:0 0 6px}
.hint{color:#6b7280;font-size:13px;margin:0 0 22px}
.btn-primary{display:block;width:100%;box-sizing:border-box;padding:12px 16px;border-radius:8px;background:#2563eb;color:#fff;font-size:15px;font-weight:500;text-align:center;text-decoration:none}
.btn-primary:hover{background:#1d4ed8}
"""


def _html_page(
    body: str,
    status_code: int = 200,
    *,
    title: str = "Phnix MCP 登录",
    head_extra: str = "",
) -> HTMLResponse:
    return HTMLResponse(
        f'<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(title)}</title>{head_extra}<style>{_STYLE}</style></head>"
        f'<body><div class="card">{body}</div></body></html>',
        status_code=status_code,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def render_success_page(
    redirect_to: str | None,
    *,
    user_display_name: str | None = None,
    delay_ms: int = 1500,
) -> HTMLResponse:
    user_html = (
        f'<p class="user">{escape(user_display_name)}，你已完成身份认证</p>'
        if user_display_name
        else '<p class="user">你已完成身份认证</p>'
    )
    if redirect_to:
        seconds = max(1, round(delay_ms / 1000))
        meta = f'<meta http-equiv="refresh" content="{seconds};url={escape(redirect_to, quote=True)}">'
        js_url = json.dumps(redirect_to, ensure_ascii=False).replace("<", "\\u003c")
        body = (
            '<div class="center">'
            '<div class="brand">PHNIX MCP</div>'
            '<div class="check"><svg width="32" height="32" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">'
            '<polyline points="20 6 9 17 4 12"></polyline></svg></div>'
            "<h1>Phnix MCP 授权成功</h1>"
            f"{user_html}"
            f'<p class="hint" id="redirect-hint">{seconds} 秒后自动返回客户端完成连接…</p>'
            f'<a class="btn-primary" id="continue-btn" href="{escape(redirect_to, quote=True)}">立即返回客户端</a>'
            "</div>"
            f"<script>(function(){{var url={js_url};"
            f"setTimeout(function(){{window.location.replace(url);}},{int(delay_ms)});}})();</script>"
        )
    else:
        meta = ""
        body = (
            '<div class="center">'
            '<div class="brand">PHNIX MCP</div>'
            '<div class="check"><svg width="32" height="32" viewBox="0 0 24 24" fill="none" '
            'stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">'
            '<polyline points="20 6 9 17 4 12"></polyline></svg></div>'
            "<h1>Phnix MCP 授权成功</h1>"
            f"{user_html}"
            '<p class="hint">现在可以关闭此页面了</p>'
            "</div>"
        )
    return _html_page(body, title="Phnix MCP 授权成功", head_extra=meta)


def render_error_page(message: str, status_code: int = 400) -> HTMLResponse:
    return _html_page(
        f'<div class="brand">PHNIX MCP</div><h1>授权未完成</h1><div class="err">{escape(message)}</div>',
        status_code=status_code,
        title="Phnix MCP 授权未完成",
    )


def render_provider_picker_page(txn_id: str, options: list[tuple[str, str]]) -> HTMLResponse:
    buttons = "".join(
        f'<a class="link-btn" href="/oauth/login/{quote(txn_id, safe="")}?provider={quote(name, safe="")}">'
        f"{escape(label)}</a>"
        for name, label in options
    )
    return _html_page(f"<h1>请选择登录方式</h1>{buttons}")


def render_password_form_page(
    action_url: str,
    title: str = "账号密码登录",
    error: str | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    error_html = f'<div class="err">{escape(error)}</div>' if error else ""
    body = (
        f"<h1>{escape(title)}</h1>{error_html}"
        f'<form method="post" action="{escape(action_url, quote=True)}">'
        '<label for="username">用户名</label>'
        '<input id="username" name="username" type="text" autocomplete="username" required autofocus>'
        '<label for="password">密码</label>'
        '<input id="password" name="password" type="password" autocomplete="current-password" required>'
        '<button type="submit">登录并授权</button></form>'
    )
    return _html_page(body, status_code=status_code)
