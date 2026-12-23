#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import sys
import time
import random
import smtplib
import urllib.parse
import requests
from email.mime.text import MIMEText
from email.header import Header
from typing import Optional
from seleniumbase import SB

EMAIL              = (os.environ.get("EMAIL") or "").strip()
PASSWORD           = os.environ.get("PASSWORD") or ""
TG_CHAT_ID         = (os.environ.get("TG_CHAT_ID") or "").strip()
TG_BOT_TOKEN       = (os.environ.get("TG_BOT_TOKEN") or "").strip()
GMAIL_USER         = (os.environ.get("GMAIL_USER") or "").strip()
GMAIL_APP_PASSWORD = (os.environ.get("GMAIL_APP_PASSWORD") or "").replace(" ", "").strip()
MAIL_TO            = (os.environ.get("MAIL_TO") or "").strip() or GMAIL_USER

BASE_URL = "https://dashboard.katabump.com"

if not (EMAIL and PASSWORD):
    print("ℹ️ 未配置 EMAIL 和 PASSWORD，脚本终止。")
    sys.exit(1)


def send_telegram_message(message: str):
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("⚠️ Telegram 未配置，跳过 TG 通知")
        return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    try:
        resp = requests.post(url, json={"chat_id": TG_CHAT_ID, "text": message}, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram API error: {data.get('description')}")
        print("✅ Telegram 通知已发送")
    except Exception as e:
        print(f"❌ Telegram 发送失败: {e}")


def send_gmail_message(subject: str, message: str):
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        print("⚠️ Gmail 未配置，跳过邮件通知")
        return
    try:
        msg = MIMEText(message, "plain", "utf-8")
        msg["From"] = GMAIL_USER
        msg["To"] = MAIL_TO
        msg["Subject"] = Header(subject, "utf-8")

        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=15) as server:
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, [MAIL_TO], msg.as_string())
        print(f"✅ Gmail 通知已发送至 {MAIL_TO}")
    except Exception as e:
        print(f"❌ Gmail 发送失败: {e}")


def format_notification(status: str, extra: str = "", error: str = "", next_date: str = "") -> str:
    local_time = time.gmtime(time.time() + 8 * 3600)
    now = time.strftime("%Y-%m-%d %H:%M:%S", local_time)
    if "@" in EMAIL:
        name, domain = EMAIL.split("@", 1)
        masked_email = f"{name[:2]}****{name[-2:]}@{domain}" if len(name) > 4 else f"{name[0]}****@{domain}"
    else:
        masked_email = EMAIL[:1] + "****"

    lines = [
        "🇫🇷 KataBump 自动续期通知",
        "",
        f"{status}",
        f"👤 登录账户: {masked_email}",
    ]
    if next_date:
        lines.append(f"📅 下次可续期: {next_date}")
    if extra:
        lines.append(extra)
    if error:
        lines.append(f"⚠️ 错误信息: {error}")
    lines.append(f"⏱️ 执行时间: {now}")
    return "\n".join(lines)


def notify(status: str, extra: str = "", error: str = "", next_date: str = ""):
    message = format_notification(status, extra=extra, error=error, next_date=next_date)
    subject = f"KataBump 自动续期通知 - {status}"
    send_telegram_message(message)
    send_gmail_message(subject, message)


def cdp_eval(sb, expr, default=None):
    try:
        res = sb.cdp.evaluate(expr)
        return default if res is None else res
    except Exception:
        return default


def safe_screenshot(sb, filename: str):
    try:
        sb.cdp.save_screenshot(filename)
        print(f"📷 已保存截图: {filename}")
    except Exception as e:
        print(f"⚠️ 保存截图 {filename} 失败: {e}")


def diag_turnstile_dom(sb):
    snap = cdp_eval(sb, """
        (function() {
            var out = [];
            var ifr = document.querySelectorAll('iframe');
            out.push('top-doc iframes: ' + ifr.length);
            for (var i = 0; i < ifr.length; i++) {
                var r = ifr[i].getBoundingClientRect();
                out.push('iframe w=' + Math.round(r.width) + ' h=' + Math.round(r.height) + ' src=' + (ifr[i].src || '').slice(0, 90));
            }
            var ts = document.querySelectorAll('[class*="turnstile"], [id*="turnstile"], input[name="cf-turnstile-response"]');
            out.push('turnstile-ish elements: ' + ts.length);
            out.push('window.turnstile=' + (typeof window.turnstile) + ' readyState=' + document.readyState);
            return out.join('\\n');
        })()
    """, "")
    for line in str(snap).splitlines():
        print("   [diag] " + line)


TURNSTILE_TOKEN_EXPR = """
(function() {
    try {
        if (window.turnstile && typeof window.turnstile.getResponse === 'function') {
            var r = window.turnstile.getResponse();
            if (typeof r === 'string' && r.trim().length > 20) return r.trim();
        }
    } catch (e) {}
    var selectors = [
        'input[name="cf-turnstile-response"]',
        'textarea[name="cf-turnstile-response"]',
        'input[name="g-recaptcha-response"]',
        '[data-cf-turnstile-response]'
    ];
    for (var i = 0; i < selectors.length; i++) {
        var els = document.querySelectorAll(selectors[i]);
        for (var j = 0; j < els.length; j++) {
            var v = (els[j].value || els[j].getAttribute('data-cf-turnstile-response') || '').trim();
            if (v.length > 20) return v;
        }
    }
    return '';
})()
"""

TURNSTILE_EXISTS_EXPR = """
Boolean(document.querySelector(
    'input[name="cf-turnstile-response"], iframe[src*="challenges.cloudflare.com"], .cf-turnstile, [data-sitekey]'
))
"""


def turnstile_token(sb) -> str:
    val = cdp_eval(sb, TURNSTILE_TOKEN_EXPR, "")
    return val if isinstance(val, str) else ""


def wait_turnstile_present(sb, timeout=12) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cdp_eval(sb, TURNSTILE_EXISTS_EXPR, False):
            return True
        time.sleep(1)
    return False


def click_turnstile(sb, prefer_coords: bool = False) -> bool:
    if not prefer_coords:
        for fn_name in ("solve_captcha", "gui_click_captcha", "click_captcha"):
            fn = getattr(sb.cdp, fn_name, None)
            if callable(fn):
                try:
                    print(f"🖱️ 尝试 sb.cdp.{fn_name}()")
                    fn()
                    return True
                except Exception as e:
                    print(f"⚠️ sb.cdp.{fn_name} 失败: {e}")

    coords = cdp_eval(sb, """
        (function() {
            var box = document.querySelector('#renew-modal .cf-turnstile, #renew-modal [data-sitekey], .cf-turnstile, [data-sitekey], iframe[src*="challenges.cloudflare.com"]');
            if (!box) return null;
            box.scrollIntoView({block: 'center', inline: 'center'});
            var r = box.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) return null;
            var chromeTop = Math.max(0, (window.outerHeight || 0) - (window.innerHeight || 0));
            var chromeLeft = Math.max(0, Math.round(((window.outerWidth || 0) - (window.innerWidth || 0)) / 2));
            return {
                vx: Math.round(r.left + 28),
                vy: Math.round(r.top + r.height / 2),
                sx: Math.round((window.screenX || 0) + chromeLeft + r.left + 28),
                sy: Math.round((window.screenY || 0) + chromeTop + r.top + r.height / 2)
            };
        })()
    """)
    if isinstance(coords, dict):
        if hasattr(sb.cdp, "gui_click_x_y"):
            try:
                print(f"🖱️ 滚动后屏幕坐标点击 ({coords['sx']},{coords['sy']}) [视口 ({coords['vx']},{coords['vy']})]")
                sb.cdp.gui_click_x_y(int(coords["sx"]), int(coords["sy"]))
                return True
            except Exception as e:
                print(f"⚠️ CDP 屏幕坐标点击失败: {e}")
        if hasattr(sb.cdp, "mouse_click"):
            try:
                print(f"🖱️ CDP 视口 mouse_click ({coords['vx']},{coords['vy']})")
                sb.cdp.mouse_click(int(coords["vx"]), int(coords["vy"]))
                return True
            except Exception as e:
                print(f"⚠️ CDP mouse_click 失败: {e}")
    return False


def solve_turnstile(sb, timeout=60, tag="Turnstile", first_wait=8) -> bool:
    if len(turnstile_token(sb)) > 20:
        return True

    for _ in range(first_wait):
        tok = turnstile_token(sb)
        if len(tok) > 20:
            print(f"✅ {tag}已自动通过(token_len={len(tok)})")
            return True
        time.sleep(1)

    tag_slug = tag.lower().replace(" ", "_")
    deadline = time.time() + timeout
    clicks = 0

    while time.time() < deadline and clicks < 3:
        clicks += 1
        use_coords = clicks >= 2
        print(f"🖱️ 第 {clicks} 次点击 {tag} 验证框（{'坐标兜底' if use_coords else 'CDP 内置'}）...")
        click_turnstile(sb, prefer_coords=use_coords)
        time.sleep(3)

        for tick in range(10):
            time.sleep(2)
            tok = turnstile_token(sb)
            if len(tok) > 20:
                print(f"✅ {tag}已通过(token_len={len(tok)})")
                return True
            if tick % 4 == 3:
                print(f"   [{tag} wait] tick={tick + 1} token_len=0")
        time.sleep(random.uniform(1.0, 2.0))

    tok = turnstile_token(sb)
    ok = len(tok) > 20
    if not ok:
        diag_turnstile_dom(sb)
        safe_screenshot(sb, f"{tag_slug}_failed.png")
    print(f"{'✅' if ok else '❌'} {tag}{'已通过' if ok else '未通过'}")
    return ok


def get_current_ip(proxy_server: str = "") -> str:
    proxies = None
    if proxy_server:
        curl_proxy = "socks5h://" + proxy_server[len("socks5://"):] if proxy_server.startswith("socks5://") else proxy_server
        proxies = {"http": curl_proxy, "https": curl_proxy}
    response = requests.get("https://api.ip.sb/ip", proxies=proxies, timeout=15)
    response.raise_for_status()
    return response.text.strip()


def fill_input_cdp(sb, selectors: list, value: str, label: str) -> bool:
    for sel in selectors:
        try:
            if sb.cdp.is_element_present(sel):
                sb.cdp.click(sel)
                sb.cdp.press_keys(sel, value)
                print(f"✅ 已填写 {label} ({sel})")
                return True
        except Exception:
            pass
    return False


def click_see_link_js(sb) -> str:
    return str(cdp_eval(sb, """
        (function() {
            var links = document.querySelectorAll('a');
            for (var i = 0; i < links.length; i++) {
                var txt = (links[i].innerText || '').trim();
                var r = links[i].getBoundingClientRect();
                if (r.width > 0 && r.height > 0 && /^see$/i.test(txt)) {
                    links[i].scrollIntoView({block: 'center', inline: 'center'});
                    links[i].click();
                    return links[i].href || 'See';
                }
            }
            var fallback = document.querySelector('a[href*="/servers/edit"]');
            if (fallback) {
                fallback.click();
                return fallback.href || 'servers/edit';
            }
            return '';
        })()
    """, "") or "")


def click_outer_renew_btn_js(sb) -> bool:
    return bool(cdp_eval(sb, """
        (function() {
            var btns = document.querySelectorAll('button, a[role="button"]');
            for (var i = 0; i < btns.length; i++) {
                var el = btns[i];
                if (el.closest('#renew-modal')) continue;
                var r = el.getBoundingClientRect();
                if (r.width <= 0 || r.height <= 0) continue;
                var txt = (el.innerText || '').trim();
                if (/^renew$/i.test(txt)) {
                    el.scrollIntoView({block: 'center', inline: 'center'});
                    el.click();
                    return true;
                }
            }
            return false;
        })()
    """, False))


def is_modal_visible_js(sb) -> bool:
    return bool(cdp_eval(sb, """
        (function() {
            var m = document.querySelector('#renew-modal');
            if (!m) return false;
            var style = window.getComputedStyle(m);
            var r = m.getBoundingClientRect();
            return style.display !== 'none' && style.visibility !== 'hidden' && r.width > 0 && r.height > 0;
        })()
    """, False))


def click_modal_confirm_renew_js(sb) -> bool:
    return bool(cdp_eval(sb, """
        (function() {
            var m = document.querySelector('#renew-modal');
            if (!m) return false;
            var btns = m.querySelectorAll('button, input[type="submit"]');
            for (var i = 0; i < btns.length; i++) {
                var el = btns[i];
                var txt = (el.innerText || el.value || '').trim();
                if (!el.disabled && /renew|confirm|submit/i.test(txt)) {
                    el.click();
                    return true;
                }
            }
            return false;
        })()
    """, False))


def extract_cooldown_date(url: str, page_text: str) -> Optional[str]:
    """从页面文案或 URL 参数（renew-error=...as of 27 December...）中提取下次可续期日期"""
    decoded_url = urllib.parse.unquote(url.replace("+", " "))
    for source in (page_text, decoded_url):
        m = re.search(r"as of\s+([^\(\n\r&]+)", source, re.I)
        if m:
            return m.group(1).strip()
        m2 = re.search(r"available\s+(?:on|after)\s+([^\(\n\r&]+)", source, re.I)
        if m2:
            return m2.group(1).strip()
    return None


def main() -> int:
    print("#" * 30)
    print("   KataBump 自动续期 (CDP Mode)")
    print("#" * 30)

    IS_PROXY = os.environ.get("IS_PROXY", "false").lower() == "true"
    PROXY_SERVER = os.environ.get("PROXY_SERVER", "").strip() or "socks5://127.0.0.1:1080"
    if PROXY_SERVER.startswith("socks5h://"):
        PROXY_SERVER = "socks5://" + PROXY_SERVER[len("socks5h://"):]
    HEADLESS = os.environ.get("HEADLESS", "false").lower() == "true"

    sb_kwargs = {"uc": True, "headless": HEADLESS, "locale_code": "en-US"}
    if IS_PROXY:
        print(f"🔗 挂载代理: {PROXY_SERVER}")
        sb_kwargs["proxy"] = PROXY_SERVER
    else:
        print("🍭 未使用代理，直连访问")

    with SB(**sb_kwargs) as sb:
        try:
            ip = get_current_ip(PROXY_SERVER if IS_PROXY else "")
            print(f"📍 当前出口IP: {ip}")
        except Exception as e:
            print(f"⚠️ 获取出口 IP 失败: {e}")

        # ==================== 1. 登录 ====================
        login_ok = False
        print("🚀 启动浏览器 (activate_cdp_mode)...")
        try:
            login_url = f"{BASE_URL}/auth/login"
            print(f"🌐 访问 {login_url}")
            sb.activate_cdp_mode(login_url)
            sb.cdp.sleep(5)

            if not fill_input_cdp(sb, ['input[name="email"]', 'input[type="email"]', '#email'], EMAIL, "邮箱"):
                safe_screenshot(sb, "login_no_email_input.png")
                notify("❌ 登录失败", error="未找到邮箱输入框")
                return 1
            sb.cdp.sleep(1)

            if not fill_input_cdp(sb, ['input[name="password"]', 'input[type="password"]', '#password'], PASSWORD, "密码"):
                safe_screenshot(sb, "login_no_pwd_input.png")
                notify("❌ 登录失败", error="未找到密码输入框")
                return 1
            sb.cdp.sleep(2)

            if wait_turnstile_present(sb, timeout=12):
                print("🛡️ 处理 Login_Turnstile 验证...")
                ts_ok = solve_turnstile(sb, timeout=60, tag="Login_Turnstile", first_wait=8)
                if not ts_ok:
                    print("❌ 登录界面 Turnstile 未通过，终止提交")
            else:
                print("ℹ️ 登录页未检测到 Turnstile")
                ts_ok = True

            if ts_ok:
                sb.cdp.sleep(1)
                clicked_submit = cdp_eval(sb, """
                    (function() {
                        var btn = document.querySelector('button[type="submit"], input[type="submit"]');
                        if (btn) { btn.click(); return true; }
                        var btns = document.querySelectorAll('button');
                        for (var i = 0; i < btns.length; i++) {
                            if (/login|sign in/i.test(btns[i].innerText || '')) {
                                btns[i].click();
                                return true;
                            }
                        }
                        return false;
                    })()
                """, False)
                print(f"🖱️ 提交登录按钮: {clicked_submit}")

                deadline = time.time() + 20
                while time.time() < deadline:
                    cur = sb.cdp.get_current_url()
                    if "/auth/login" not in cur:
                        break
                    time.sleep(1)

                current_url = sb.cdp.get_current_url()
                current_title = sb.cdp.get_title()
                print(f"📝 登录后 URL: {current_url}, Title: {current_title}")

                if "/auth/login" not in current_url:
                    login_ok = True
                    print("✅ KataBump 登录成功")
                else:
                    safe_screenshot(sb, "login_failed.png")
                    print(f"❌ 登录后仍停留在登录页: {current_url}")
        except Exception as e:
            safe_screenshot(sb, "login_exception.png")
            print(f"❌ 登录过程异常: {type(e).__name__}: {str(e)[:150]}")

        if not login_ok:
            notify("❌ 登录失败", error="KataBump 登录未通过（可能为 Turnstile 拦截或凭据错误）")
            return 1

        # ==================== 2. 进入服务器详情页 ====================
        sb.cdp.sleep(3)
        see_href = click_see_link_js(sb)
        print(f"🧭 点击 See 入口: {see_href or '未找到'}")
        if not see_href:
            safe_screenshot(sb, "dashboard_no_see.png")
            notify("❌ 续期失败", error="控制台未找到 See 入口（服务器列表为空或页面结构变化）")
            return 1

        sb.cdp.sleep(5)
        server_url = sb.cdp.get_current_url()
        print(f"📝 服务器详情页 URL: {server_url}")

        # ==================== 3. 执行续期流程 ====================
        for attempt in range(1, 4):
            print(f"\n🔄 [第 {attempt}/3 次尝试] 查找 Renew 按钮...")
            if not click_outer_renew_btn_js(sb):
                safe_screenshot(sb, "no_renew_button.png")
                print("❌ 未找到外部 Renew 按钮")
                notify("❌ 续期失败", error="服务器详情页未找到 Renew 按钮")
                return 1

            print("🖱️ 已点击外部 Renew 按钮，等待模态框...")
            modal_ready = False
            for _ in range(10):
                if is_modal_visible_js(sb):
                    modal_ready = True
                    break
                time.sleep(1)

            if not modal_ready:
                print("⚠️ 模态框未弹出，刷新重试...")
                sb.cdp.refresh()
                sb.cdp.sleep(4)
                continue

            sb.cdp.sleep(2)
            if wait_turnstile_present(sb, timeout=10):
                print("🛡️ 检测到续期弹窗 Turnstile，开始验证...")
                if not solve_turnstile(sb, timeout=60, tag="Renew_Turnstile", first_wait=6):
                    print("⚠️ 续期弹窗 Turnstile 未通过，刷新重试...")
                    sb.cdp.refresh()
                    sb.cdp.sleep(4)
                    continue
            else:
                print("ℹ️ 续期弹窗未检测到 Turnstile，直接提交")

            sb.cdp.sleep(1)
            if not click_modal_confirm_renew_js(sb):
                print("⚠️ 未找到弹窗内 Renew 确认按钮，刷新重试...")
                sb.cdp.refresh()
                sb.cdp.sleep(4)
                continue

            print("🖱️ 已点击弹窗内 Renew 确认按钮，等待结果...")
            sb.cdp.sleep(6)

            cur_url = sb.cdp.get_current_url()
            try:
                page_text = sb.cdp.get_text("body")
            except Exception:
                page_text = ""

            decoded_url = urllib.parse.unquote(cur_url.replace("+", " "))
            combined = f"{decoded_url}\n{page_text}"
            print(f"📝 提交后 URL: {cur_url}")

            # 情况 A: 未到续期时间（冷却中）
            if any(k in combined.lower() for k in ("can't renew", "cannot renew", "not yet", "renew-error=you can", "too early", "already renewed")):
                next_date = extract_cooldown_date(cur_url, page_text) or "未知（请查看后台）"
                print(f"⏳ 暂未到续期时间，下次可用: {next_date}")
                notify("⏳ 未到续期时间", next_date=next_date)
                return 0

            # 情况 B: 验证码报错 -> 刷新重试
            if any(k in combined.lower() for k in ("captcha", "turnstile", "invalid verification", "verify you are human")):
                print("⚠️ 检测到验证码错误提示，刷新页面重试...")
                sb.cdp.refresh()
                sb.cdp.sleep(4)
                continue

            # 情况 C: 模态框已关闭且无错误 -> 续期成功
            if not is_modal_visible_js(sb) and "renew-error" not in cur_url.lower():
                print("✅ 模态框已关闭且无报错，续期成功！")
                notify("✅ 续期成功", extra="服务器已完成本次续期")
                return 0

            # 情况 D: 页面仍有 renew-error 但非冷却
            if "renew-error" in cur_url.lower():
                err_match = re.search(r"renew-error=([^&]+)", decoded_url, re.I)
                err_msg = err_match.group(1).strip() if err_match else decoded_url
                print(f"⚠️ 检测到 renew-error: {err_msg}")
                if attempt < 3:
                    sb.cdp.refresh()
                    sb.cdp.sleep(4)
                    continue
                safe_screenshot(sb, "renew_error.png")
                notify("❌ 续期失败", error=err_msg[:200])
                return 1

            print("⚠️ 状态不明确，刷新页面重试...")
            sb.cdp.refresh()
            sb.cdp.sleep(4)

        safe_screenshot(sb, "renew_failed_final.png")
        notify("❌ 续期失败", error="连续 3 次尝试均未能确认续期成功，请查看失败截图与日志")
        return 1


if __name__ == "__main__":
    sys.exit(main())
