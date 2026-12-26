#!/usr/bin/env python3
"""
Check UniXNU/UniXNU-sheng for new releases and new main-branch commits,
and send a UTF-8 email notification via smtp.163.com:465 (SSL).
Zero external dependencies (Python 3 stdlib only).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import pathlib
import smtplib
import ssl
import urllib.error
import urllib.request
from email.message import EmailMessage

TARGET_REPO = "UniXNU/UniXNU-sheng"
API_BASE = f"https://api.github.com/repos/{TARGET_REPO}"
STATE_PATH = pathlib.Path("state/state.json")
TZ_CST = dt.timezone(dt.timedelta(hours=8))
HIGHLIGHT_KEYWORDS = ("usb", "ucsi", "dwc3", "xhci", "dock", "hub", "otg", "dp", "display", "macos", "audio", "wifi", "sleep")


def gh_get(url: str, token: str | None) -> dict | list:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "unixnu-sheng-watcher/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fmt_cst(iso_ts: str | None) -> str:
    if not iso_ts:
        return "未知时间"
    try:
        parsed = dt.datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return parsed.astimezone(TZ_CST).strftime("%Y-%m-%d %H:%M:%S CST")
    except Exception:
        return iso_ts


def has_highlight(text: str) -> bool:
    low = text.lower()
    return any(k in low for k in HIGHLIGHT_KEYWORDS)


def send_email(subject: str, text_body: str, html_body: str) -> None:
    smtp_user = os.environ["SMTP_USER"].strip()
    smtp_to = os.environ["SMTP_TO"].strip()
    smtp_pass = os.environ["SMTP_PASS"].strip()

    msg = EmailMessage()
    msg["From"] = smtp_user
    msg["To"] = smtp_to
    msg["Subject"] = subject
    msg.set_content(text_body, charset="utf-8")
    msg.add_alternative(html_body, subtype="html", charset="utf-8")

    context = ssl.create_default_context()
    with smtplib.SMTP_SSL("smtp.163.com", 465, context=context, timeout=30) as smtp:
        smtp.login(smtp_user, smtp_pass)
        smtp.send_message(msg)
    print(f"[OK] Email sent: {subject}")


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or None
    send_test = os.environ.get("SEND_TEST_EMAIL", "").lower() == "true"

    releases = gh_get(f"{API_BASE}/releases?per_page=5", token)
    commits = gh_get(f"{API_BASE}/commits?sha=main&per_page=15", token)
    if not isinstance(commits, list) or not commits:
        raise RuntimeError("No commits returned from GitHub API")

    latest_rel = releases[0] if isinstance(releases, list) and releases else None
    latest_rel_tag = latest_rel.get("tag_name") if latest_rel else None
    latest_rel_id = latest_rel.get("id") if latest_rel else None
    latest_commit_raw = commits[0]
    latest_sha = latest_commit_raw["sha"]

    prev: dict | None = None
    if STATE_PATH.is_file():
        prev = json.loads(STATE_PATH.read_text(encoding="utf-8"))

    new_release = (prev is not None) and (latest_rel_tag != prev.get("latest_release_tag"))
    prev_sha = prev.get("latest_main_sha") if prev else None
    has_new_commits = (prev is not None) and (latest_sha != prev_sha)

    new_commit_list: list[dict] = []
    if has_new_commits and prev_sha:
        try:
            cmp_data = gh_get(f"{API_BASE}/compare/{prev_sha}...{latest_sha}", token)
            if isinstance(cmp_data, dict) and isinstance(cmp_data.get("commits"), list):
                new_commit_list = list(reversed(cmp_data["commits"]))
        except urllib.error.HTTPError:
            new_commit_list = []
        if not new_commit_list:
            for c in commits:
                if c["sha"] == prev_sha:
                    break
                new_commit_list.append(c)

    if not send_test and prev is not None and not new_release and not has_new_commits:
        print(f"No updates detected (release={latest_rel_tag}, main={latest_sha[:8]}).")
        return 0

    now_cst = dt.datetime.now(TZ_CST).strftime("%Y-%m-%d %H:%M:%S CST")
    should_send = send_test or (prev is not None and (new_release or has_new_commits))

    if should_send:
        n_commits = len(new_commit_list)
        if send_test:
            subject = f"[UniXNU-sheng 监控] 云端监控已开启（测试邮件）"
        elif new_release and has_new_commits:
            subject = f"[UniXNU-sheng 新版本] {latest_rel_tag} 发布 + main 新增 {n_commits} 条提交"
        elif new_release:
            subject = f"[UniXNU-sheng 新版本] {latest_rel_tag} 发布"
        else:
            subject = f"[UniXNU-sheng 更新] main 新增 {n_commits} 条提交"

        text_lines = [
            f"监控仓库：https://github.com/{TARGET_REPO}",
            f"检查时间：{now_cst}",
            "",
        ]
        html_parts = [
            f"<h2>UniXNU-sheng 更新通知</h2>",
            f"<p><strong>监控仓库：</strong><a href='https://github.com/{TARGET_REPO}'>{TARGET_REPO}</a><br>"
            f"<strong>检查时间：</strong>{html.escape(now_cst)}</p>",
        ]

        if send_test:
            text_lines.extend([
                "这是一封测试邮件，说明你的 GitHub 云端 24 小时监控已正常打通 163 SMTP。",
                "以后每 30 分钟自动检查一次，仅在发现新 Release 或 main 分支新提交时才发邮件提醒。",
                "",
            ])
            html_parts.append(
                "<p>这是一封测试邮件，说明你的 GitHub 云端 24 小时监控已正常打通 163 SMTP。"
                "以后每 30 分钟自动检查一次，仅在发现新 Release 或 <code>main</code> 分支新提交时才发邮件提醒。</p>"
            )

        if latest_rel:
            rel_title = latest_rel.get("name") or latest_rel_tag or "(无标题)"
            rel_url = latest_rel.get("html_url") or f"https://github.com/{TARGET_REPO}/releases"
            rel_pub = fmt_cst(latest_rel.get("published_at"))
            rel_body = (latest_rel.get("body") or "").strip()[:1200]
            badge = "【新发布】" if new_release else "【当前基线】"
            text_lines.extend([
                f"{badge} Release：{latest_rel_tag} — {rel_title}",
                f"发布时间：{rel_pub}",
                f"链接：{rel_url}",
            ])
            if rel_body:
                text_lines.append("说明：\n" + rel_body)
            text_lines.append("")

            html_parts.append(
                f"<h3>{html.escape(badge)} Release: {html.escape(str(latest_rel_tag))} — {html.escape(str(rel_title))}</h3>"
                f"<p>发布时间：{html.escape(rel_pub)}<br>"
                f"<a href='{html.escape(rel_url)}'>{html.escape(rel_url)}</a></p>"
            )
            if rel_body:
                html_parts.append(
                    f"<pre style='background:#f6f8fa;padding:10px;border-radius:6px;white-space:pre-wrap;'>"
                    f"{html.escape(rel_body)}</pre>"
                )

        if new_commit_list:
            text_lines.append(f"main 分支新增提交（{len(new_commit_list)} 条）：")
            html_parts.append(f"<h3>main 分支新增提交（{len(new_commit_list)} 条）</h3><ul>")
            for c in new_commit_list[:20]:
                sha8 = c["sha"][:8]
                msg = (c.get("commit", {}).get("message") or "").splitlines()[0]
                date_cst = fmt_cst(c.get("commit", {}).get("committer", {}).get("date"))
                curl = c.get("html_url") or f"https://github.com/{TARGET_REPO}/commit/{c['sha']}"
                tag = "[重点] " if has_highlight(msg) else ""
                text_lines.append(f"- {tag}{sha8} ({date_cst}) {msg}\n  {curl}")
                style = "color:#b45309;font-weight:bold;" if tag else ""
                html_parts.append(
                    f"<li><span style='{style}'>{html.escape(tag)}</span>"
                    f"<code>{html.escape(sha8)}</code> ({html.escape(date_cst)}) "
                    f"<a href='{html.escape(curl)}'>{html.escape(msg)}</a></li>"
                )
            html_parts.append("</ul>")
            text_lines.append("")
        else:
            latest_msg = (latest_commit_raw.get("commit", {}).get("message") or "").splitlines()[0]
            latest_date = fmt_cst(latest_commit_raw.get("commit", {}).get("committer", {}).get("date"))
            latest_url = latest_commit_raw.get("html_url") or f"https://github.com/{TARGET_REPO}/commit/{latest_sha}"
            text_lines.extend([
                f"当前 main 最新提交：{latest_sha[:8]} ({latest_date}) {latest_msg}",
                f"链接：{latest_url}",
                "",
            ])
            html_parts.append(
                f"<p><strong>当前 main 最新提交：</strong><code>{html.escape(latest_sha[:8])}</code> "
                f"({html.escape(latest_date)}) <a href='{html.escape(latest_url)}'>{html.escape(latest_msg)}</a></p>"
            )

        text_lines.append("— 由 GitHub Actions (unixnu-sheng-watcher) 自动发送")
        html_parts.append("<hr><p style='color:#666;font-size:12px;'>由 GitHub Actions (unixnu-sheng-watcher) 自动发送</p>")

        send_email(subject, "\n".join(text_lines), "\n".join(html_parts))
    else:
        print(f"Recording initial baseline without email (release={latest_rel_tag}, main={latest_sha[:8]}).")

    new_state = {
        "repo": TARGET_REPO,
        "latest_release_tag": latest_rel_tag,
        "latest_release_id": latest_rel_id,
        "latest_main_sha": latest_sha,
        "updated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(new_state, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] Saved state: {json.dumps(new_state)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
