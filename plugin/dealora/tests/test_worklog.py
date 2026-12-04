"""The per-turn state summary and the day's work log."""

from datetime import datetime, timedelta

from dealora import inbox, worklog
from dealora.ops_store import HK


def iso(now, minutes=0):
    return (now + timedelta(minutes=minutes)).isoformat(timespec="seconds")


def test_state_summary_says_what_she_needs_each_turn(store, company):
    now = datetime.now(HK).replace(hour=14, minute=5, second=0, microsecond=0)
    store.add_company("Pool A")
    waiting = store.add_company("Waiting Ltd", stage="emailed")
    store.receive_email(waiting["id"], "a@waiting.example", "dora@dealora.example", "Re: hi", "tell me more")
    store.agenda_add("跟进 Baz", iso(now, -30), company_id=waiting["id"], kind="follow_up")
    store.agenda_add("给 Acme 写首封", iso(now, 85), company_id=company["id"])
    store.work_order_add("调研 Foo Ltd 的业务", "调研")
    store.decision_add("要不要给 Acme 打折", "对方问价")
    store.boss_question_add("上周回复率多少？")
    failed = inbox.add(store, "agenda_due", "2 条日程到点", "…")
    with store.connect() as db:
        db.execute("UPDATE inbox SET status = 'failed', finished_at = ?, note = '这一轮没有正常结束（failed）' WHERE id = ?",
                   (iso(now, -5), failed["id"]))

    text = worklog.state_summary(store, now, {"spent_cny": 3.2, "cap_cny": 10, "capped": False}, max_workers=3, low_water=5)
    lines = text.splitlines()
    assert lines[0] == f"[系统状态 {now:%Y-%m-%d} 周{'一二三四五六日'[now.weekday()]} 14:05 香港时间]"
    assert lines[1].startswith("在跑的子 agent：1/3 ①t_") and "调研 Foo Ltd 的业务" in lines[1]
    assert lines[2] == "日程：已到点 1｜今天还有 1｜下一条 15:30 给 Acme 写首封（Acme Ltd）"
    assert lines[3] == "客户：可发首封 1（低于 5，要补）｜待调研 1｜等回复 1｜回信待处理 1"
    assert lines[4] == "发信窗口：随时可发"
    assert lines[5] == "等老板决定：1｜还没答复老板的问题：1"
    assert lines[6] == "今日花费：¥3.20 / ¥10"
    assert lines[7].startswith(f"处理失败、系统不再重送的事件：#{failed['id']} 2 条日程到点")
    assert len(text) < 500

    inbox.add(store, "reply", "Waiting Ltd 回信", "…")
    inbox.add(store, "idle", "现在没有待处理的事", "…")
    busy = worklog.state_summary(store, now, {"spent_cny": 3.2, "cap_cny": 10, "capped": False}).splitlines()
    assert busy[2] == "收件箱：后面还有 2 条在等（其中客户回信 1 封），这一轮只做手头这一件，做完就收尾"
    assert busy[3].startswith("日程：")

    capped = worklog.state_summary(store, now, {"spent_cny": 10.4, "cap_cny": 10, "capped": True}, problems="会话库读不了")
    assert "今日已到上限" in capped and capped.splitlines()[-1] == "系统故障：会话库读不了"


def test_state_summary_says_whether_mail_can_go_out_now(store):
    monday = datetime(2026, 12, 7, 10, 0, tzinfo=HK)
    during = worklog.state_summary(store, monday, {}, send_window="hk_business_hours")
    assert "发信窗口：香港时间周一到周五 9:00–18:00，现在可发" in during
    night = worklog.state_summary(store, monday.replace(hour=22), {}, send_window="hk_business_hours")
    assert "现在不能发（信可以先写好，排到窗口开了再发）" in night
    saturday = worklog.state_summary(store, monday.replace(day=12), {}, send_window="hk_business_hours")
    assert "现在不能发" in saturday
    assert "发信窗口：随时可发" in worklog.state_summary(store, monday.replace(hour=22), {})


def test_state_summary_names_the_working_directory(store, tmp_path):
    lines = worklog.state_summary(store, datetime.now(HK), {}, desk=tmp_path / "desk").splitlines()
    assert lines[-1] == f"工作目录：{tmp_path / 'desk'}（文件都写在这里面，用完整路径）"


def test_state_summary_on_an_empty_database(store):
    text = worklog.state_summary(store, datetime.now(HK), {})
    assert "在跑的子 agent：0/3" in text and "日程：已到点 0｜今天还有 0" in text and "今日花费：¥0.00 / ¥0" in text


def test_work_log_covers_the_day(store, company, tmp_path):
    day = datetime.now(HK).strftime("%Y-%m-%d")
    done, _ = inbox.add(store, "reply", "Acme 回信", "读信"), None
    store.inbox_mark_delivered(done["id"], "a" * 32)
    store.inbox_mark_running(done["id"], "turn-1")
    inbox.settle(store, done["id"])
    bad = inbox.add(store, "idle", "空闲", "没事")
    for _ in range(3):
        store.inbox_mark_delivered(bad["id"], "b" * 32)
        inbox.fail_attempt(store, bad["id"], "这一轮没有正常结束（failed）")
    store.turn_start("turn-1", session_id="s", origin="event", inbox_id=done["id"])
    store.turn_end("turn-1", outcome="completed")
    store.turn_start("turn-2", session_id="s", origin="boss")
    store.turn_end("turn-2", outcome="interrupted", exit_reason="user stop")

    order = store.work_order_add("调研 Acme 的业务", "调研", company_id=company["id"], skill="research-company")
    store.work_order_update(order["id"], status="done", duration_ms=180000, finished_at=datetime.now(HK).isoformat(timespec="seconds"),
                            result={"status": "done", "did": "看了官网和新闻", "next_step_suggestion": "明天找联系人"})
    lost = store.work_order_add("找联系人", "找")
    store.work_order_update(lost["id"], status="lost", note="网关重启时它还在跑，已中断",
                            finished_at=datetime.now(HK).isoformat(timespec="seconds"))

    sent = store.send_email(company["id"], "buyer@acme.example", "你好", "我是 Dora", from_addr="dora@dealora.example")
    store.update_company(company["id"], stage="emailed")
    reply = store.receive_email(company["id"], "buyer@acme.example", "dora@dealora.example", "Re: 你好", "聊聊", in_reply_to=sent["id"])
    store.mark_email_handled(reply["id"], "interested")
    item = store.agenda_add("跟进 Acme", "2099-01-01T10:00:00+08:00", company_id=company["id"], kind="follow_up", created_by="system")
    store.agenda_cancel(item["id"], "对方已回信")
    decision = store.decision_add("要不要打折", "对方问价", company_id=company["id"])
    store.decision_resolve(decision["id"], "可以打九折")
    store.boss_question_add("上周回复率多少？")
    store.spend_update(day, 1.0)
    store.spend_update(day, 1.5)

    text = worklog.render(store, day, usd_cny=7.2)
    assert text.startswith(f"# 工作日志 {day}")
    assert "- 主会话 2 轮：系统事件 1，老板的话 1" in text
    assert "- 处理事件 1 条，还在队列里 0 条，失败 1 条" in text
    assert "- 派出子 agent 2 个：完成 1，中断丢失 1" in text
    assert "- 邮件：发出 1 封（首封 1，跟进 0，回复 0），收到 1 封" in text
    assert "- 花费：¥3.60（估算）" in text
    assert f"#{done['id']} 客户回信「Acme 回信」→ 完成" in text
    assert f"{order['id']}｜Acme Ltd｜research-company｜调研 Acme 的业务 → 完成，用时 3 分钟" in text
    assert "  - 看了官网和新闻；建议下一步：明天找联系人" in text
    assert "发出 #1（首封）→ Acme Ltd：你好" in text and "← Acme Ltd：Re: 你好（意图 interested，已处理）" in text
    assert "Acme Ltd：已调研 → 已发信" in text
    assert f"系统新建 #{item['id']}「跟进 Acme」｜Acme Ltd｜定在 01-01 10:00" in text and "→ 已取消" in text
    assert "「要不要打折」｜Acme Ltd → 老板答复：可以打九折" in text
    assert "「上周回复率多少？」→ 还没答复" in text
    problems = text.split("## 出过的问题")[1]
    assert f"事件 #{bad['id']}「空闲」失败" in problems and f"子 agent {lost['id']}（找联系人）中断丢失" in problems
    assert "开始的一轮没有正常结束（interrupted，user stop）" in problems

    other_day = worklog.render(store, "2020-01-01")
    assert "- 主会话 0 轮" in other_day and other_day.count("- 无") >= 6

    path = worklog.write(store, tmp_path / "worklog", day)
    assert path.name == f"{day}.md" and path.read_text(encoding="utf-8").startswith(f"# 工作日志 {day}")
    assert not list((tmp_path / "worklog").glob("*.tmp"))
