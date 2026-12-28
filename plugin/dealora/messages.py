"""Text the system itself writes for the boss, in the three languages of the workbench.

Almost everything the boss reads is either written by the employee or worded by the workbench
from codes. What is left is here: the few records the system creates on its own and stores as
text, and the name of the language the employee is told to use with the boss.
"""

from __future__ import annotations

from typing import Any

LANGUAGES = ("zh-hant", "zh", "en")
DEFAULT_LANGUAGE = "zh-hant"

# How the per-turn status note names the language she speaks to the boss in.
BOSS_LANGUAGE = {
    "zh-hant": "繁體中文書面語（香港用詞，不用口語粵語），稱呼「老闆」",
    "zh": "简体中文，称呼「老板」",
    "en": "English (plain business English; address the boss as \"you\")",
}

TEXT: dict[str, dict[str, Any]] = {
    "no_next_step.title": {
        "zh-hant": "{company} 沒有下一步",
        "zh": "{company} 没有下一步",
        "en": "{company} has no next step",
    },
    "no_next_step.detail": {
        "zh-hant": "這家公司正在跟進，但目前沒有任何下一步安排，Dora 經兩次提醒仍未補上。請決定繼續跟進還是結案。",
        "zh": "这家公司正在跟进，但目前没有任何下一步安排，Dora 经两次提醒仍未补上。请决定继续跟进还是结案。",
        "en": "This company is being worked but has no next step, and Dora has not added one after two reminders. "
              "Please decide whether to keep working it or close it.",
    },
    "no_next_step.options": {
        "zh-hant": ["繼續跟進", "結案"],
        "zh": ["继续跟进", "结案"],
        "en": ["Keep working it", "Close it"],
    },
    # The daily review the system keeps on her agenda (stored under its own fixed title).
    "follow_up.first.title": {
        "zh-hant": "跟進 {company}（到期沒回就跟進）",
        "zh": "跟进 {company}（到期没回就跟进）",
        "en": "Follow up with {company} if no reply",
    },
    "follow_up.after_reply.title": {
        "zh-hant": "跟進 {company}（對方回過信，到期沒再回就跟進一次）",
        "zh": "跟进 {company}（对方回过信，到期没再回就跟进一次）",
        "en": "Follow up with {company} if they go quiet",
    },
    "follow_up.last.title": {
        "zh-hant": "跟進 {company}（已經跟進過兩次：到期仍沒回就結案）",
        "zh": "跟进 {company}（已经跟进过两次：到期仍没回就结案）",
        "en": "Last check on {company}: close if still no reply",
    },
    "follow_up.first.note": {
        "zh-hant": "到時還沒回覆，她就跟進。",
        "zh": "到时还没回复，她就跟进。",
        "en": "If they have not replied by then, she follows up.",
    },
    "follow_up.after_reply.note": {
        "zh-hant": "對方回覆過；到時沒再回，她就跟進一次。",
        "zh": "对方回复过；到时没再回，她就跟进一次。",
        "en": "They have replied before; if they go quiet, she follows up once.",
    },
    "follow_up.last.note": {
        "zh-hant": "已經跟進過兩次；到時仍沒回覆，她就結案。",
        "zh": "已经跟进过两次；到时仍没回复，她就结案。",
        "en": "She has followed up twice; if there is still no reply, she closes the file.",
    },
    "follow_up.first.next": {
        "zh-hant": "等回覆；到期沒回就跟進",
        "zh": "等回复；到期没回就跟进",
        "en": "Waiting for a reply; follow up if none",
    },
    "follow_up.after_reply.next": {
        "zh-hant": "等回覆；對方回過信，到期沒再回就跟進一次",
        "zh": "等回复；对方回过信，到期没再回就跟进一次",
        "en": "Waiting for a reply; follow up once if they go quiet",
    },
    "follow_up.last.next": {
        "zh-hant": "等回覆；已經跟進過兩次：到期仍沒回就結案",
        "zh": "等回复；已经跟进过两次：到期仍没回就结案",
        "en": "Waiting for a reply; close the file if none",
    },
    "daily_review.title": {
        "zh-hant": "每日復盤",
        "zh": "每日复盘",
        "en": "Daily review",
    },
    "daily_review.note": {
        "zh-hant": "系統每天定時提醒",
        "zh": "系统每天定时提醒",
        "en": "A reminder the system sets every day",
    },
    # The owner's mailbox stopped working: told to the boss once, as a notice in the conversation.
    "mail_problem.auth.title": {
        "zh-hant": "郵箱不接受密碼，信發不出去",
        "zh": "邮箱不接受密码，信发不出去",
        "en": "The mailbox refused its password",
    },
    "mail_problem.auth.body": {
        "zh-hant": "{address} 不接受目前存着的密碼（伺服器回覆：{detail}）。為免郵箱因多次登入失敗被鎖，"
                   "Dora 已停下發信和收信。請在終端機執行 dealora mail 重新綁定郵箱，綁好後她會自己接着做。",
        "zh": "{address} 不接受目前存着的密码（服务器回复：{detail}）。为免邮箱因多次登录失败被锁，"
              "Dora 已停下发信和收信。请在终端运行 dealora mail 重新绑定邮箱，绑好后她会自己接着做。",
        "en": "{address} no longer accepts the stored password (the server said: {detail}). So that repeated "
              "failed sign-ins do not lock the mailbox, Dora has stopped sending and reading mail. Run "
              "dealora mail in a terminal to bind the mailbox again; she carries on by herself afterwards.",
    },
    "mail_problem.connect.title": {
        "zh-hant": "連不上郵箱",
        "zh": "连不上邮箱",
        "en": "The mailbox cannot be reached",
    },
    "mail_problem.connect.body": {
        "zh-hant": "連不上 {host}（{detail}）。系統每隔幾分鐘會再試一次，這段時間的回信不會丟，連上後就會讀到。"
                   "一直連不上的話，請檢查這台電腦的網絡，或執行 dealora doctor 看看。",
        "zh": "连不上 {host}（{detail}）。系统每隔几分钟会再试一次，这段时间的回信不会丢，连上后就会读到。"
              "一直连不上的话，请检查这台电脑的网络，或运行 dealora doctor 看看。",
        "en": "{host} cannot be reached ({detail}). The system tries again every few minutes; replies that arrive "
              "meanwhile are not lost and are read once it connects. If this lasts, check this computer's network "
              "or run dealora doctor.",
    },
    "mail_uncertain.title": {
        "zh-hant": "有一封給 {company} 的信不確定有沒有發出去",
        "zh": "有一封给 {company} 的信不确定有没有发出去",
        "en": "Not sure whether an email to {company} went out",
    },
    "mail_uncertain.body": {
        "zh-hant": "剛才給 {company}（{to}）發「{subject}」時中途中斷，系統在已傳送郵件裡沒找到副本。"
                   "為免重複發信，Dora 不會自動重發；請你在郵箱的「已傳送郵件」裡看一眼，再告訴她這封信到底有沒有發出去。",
        "zh": "刚才给 {company}（{to}）发「{subject}」时中途中断，系统在已发送文件夹里没找到副本。"
              "为免重复发信，Dora 不会自动重发；请你在邮箱的「已发送」里看一眼，再告诉她这封信到底有没有发出去。",
        "en": 'Sending "{subject}" to {company} ({to}) was cut off and no copy appeared in Sent. So it is not sent '
              "twice, Dora will not resend it on her own; please check your Sent folder and let her know whether it "
              "went out.",
    },
    # The boss's phone (Telegram or WhatsApp): what she pushes there, and what the commands answer.
    "phone.decision_title": {"zh-hant": "等你決定：{title}", "zh": "等你决定：{title}", "en": "Your call: {title}"},
    "phone.recommendation": {"zh-hant": "Dora 的建議：{text}", "zh": "Dora 的建议：{text}", "en": "Dora suggests: {text}"},
    "phone.deadline": {
        "zh-hant": "期限 {when}；到時沒人回答，她會：{then}",
        "zh": "期限 {when}；到时没人回答，她会：{then}",
        "en": "By {when}; if nobody answers, she will: {then}",
    },
    "telegram.decision_footer": {
        "zh-hant": "點一個選項就是你的回答；想說別的，直接打字給她。",
        "zh": "点一个选项就是你的回答；想说别的，直接打字给她。",
        "en": "Tap an option to answer, or write to her.",
    },
    "phone.chosen": {
        "zh-hant": "關於「{title}」，我選你給的這一條：「{option}」",
        "zh": "关于「{title}」，我选你给的这一条：「{option}」",
        "en": 'About "{title}", I pick the option you gave: "{option}"',
    },
    "telegram.picked": {"zh-hant": "✓ 你選了：{option}", "zh": "✓ 你选了：{option}", "en": "✓ You chose: {option}"},
    "telegram.button_ok": {"zh-hant": "已交給 Dora", "zh": "已交给 Dora", "en": "Passed to Dora"},
    "phone.about": {"zh-hant": "關於「{title}」：{text}", "zh": "关于「{title}」：{text}", "en": 'About "{title}": {text}'},
    "whatsapp.decision_footer": {
        "zh-hant": "回覆數字就是你的回答；想說別的，直接打字給她。",
        "zh": "回复数字就是你的回答；想说别的，直接打字给她。",
        "en": "Reply with a number to answer, or write to her.",
    },
    "whatsapp.picked": {
        "zh-hant": "✓ 你選了：{option}。已交給 Dora。", "zh": "✓ 你选了：{option}。已交给 Dora。",
        "en": "✓ You chose: {option}. Passed to Dora.",
    },
    "whatsapp.welcome": {
        "zh-hant": "你好，我是 Dora。有事要你決定、客戶有意向、每日總結，我都會在這裏告訴你；要你決定的事，回覆數字就是回答。"
                   "有事隨時打字給我；/help 看我還能做甚麼。",
        "zh": "你好，我是 Dora。有事要你决定、客户有意向、每日总结，我都会在这里告诉你；要你决定的事，回复数字就是回答。"
              "有事随时打字给我；/help 看我还能做什么。",
        "en": "Hello, this is Dora. I will tell you here when something needs your decision (reply with a number to "
              "answer), when a buyer is interested, and how the day went. Write to me any time; /help shows what else "
              "I can do.",
    },
    "phone.settled": {
        "zh-hant": "這件事已經定了：{answer}", "zh": "这件事已经定了：{answer}", "en": "Already decided: {answer}",
    },
    "phone.gone": {
        "zh-hant": "找不到這件事了", "zh": "找不到这件事了", "en": "This decision is no longer there",
    },
    "phone.no_words": {
        "zh-hant": "（她處理完了，這一輪沒有留話。）", "zh": "（她处理完了，这一轮没有留话。）",
        "en": "(Done; she left no words this time.)",
    },
    "phone.busy": {
        "zh-hant": "收到。她手上這一輪做完就看你的話。",
        "zh": "收到。她手上这一轮做完就看你的话。",
        "en": "Got it. She reads this as soon as she finishes what she is doing.",
    },
    "phone.text_only": {
        "zh-hant": "她暫時只讀得懂文字訊息。", "zh": "她暂时只读得懂文字消息。", "en": "For now she reads text messages only.",
    },
    "phone.help": {
        "zh-hant": "直接打字就是和 Dora 說話。也可以用：\n/status 她在做甚麼\n/today 今天的進展\n/decisions 等你決定的事\n"
                   "/pause 讓她暫停\n/resume 讓她繼續",
        "zh": "直接打字就是和 Dora 说话。也可以用：\n/status 她在做什么\n/today 今天的进展\n/decisions 等你决定的事\n"
              "/pause 让她暂停\n/resume 让她继续",
        "en": "Write to talk to Dora. Or:\n/status what she is doing\n/today today's progress\n/decisions what waits for "
              "you\n/pause pause her\n/resume let her carry on",
    },
    "phone.not_here": {
        "zh-hant": "這個指令在這裏不能用。直接打字就是和 Dora 說話；/help 看能用的指令。",
        "zh": "这个命令在这里不能用。直接打字就是和 Dora 说话；/help 看能用的命令。",
        "en": "That command does not work here. Write to talk to Dora; /help lists what does.",
    },
    "phone.status.doing": {"zh-hant": "正在：{what}", "zh": "正在：{what}", "en": "Doing: {what}"},
    "phone.status.results": {
        "zh-hant": "看子 agent 交回的結果", "zh": "看子 agent 交回的结果", "en": "reading what her sub-agents brought back",
    },
    "phone.status.idle": {"zh-hant": "現在空閒，等下一件事。", "zh": "现在空闲，等下一件事。", "en": "Idle, waiting for the next thing."},
    "phone.status.workers": {
        "zh-hant": "子 agent：{n} 個在做", "zh": "子 agent：{n} 个在做", "en": "Helpers at work: {n}",
    },
    "phone.status.queue": {
        "zh-hant": "排着隊的事：{n} 件", "zh": "排着队的事：{n} 件", "en": "Queued for her: {n}",
    },
    "phone.status.decisions": {
        "zh-hant": "等你決定：{n} 件（/decisions）", "zh": "等你决定：{n} 件（/decisions）", "en": "Waiting for you: {n} (/decisions)",
    },
    "phone.status.spend": {"zh-hant": "今日花費（估算）：{text}", "zh": "今日花费（估算）：{text}", "en": "Spent today (estimated): {text}"},
    "phone.status.paused": {
        "zh-hant": "已暫停（{since} 起）：不發信、不開始新的工作，你的話照樣回。/resume 讓她繼續。",
        "zh": "已暂停（{since} 起）：不发信、不开始新的工作，你的话照样回。/resume 让她继续。",
        "en": "Paused since {since}: no emails, no new work; she still answers you. /resume lets her carry on.",
    },
    "phone.status.no_mail": {
        "zh-hant": "還沒有綁郵箱：她一封信也發不出去（在電腦上執行 dealora mail）。",
        "zh": "还没有绑邮箱：她一封信也发不出去（在电脑上运行 dealora mail）。",
        "en": "No mailbox bound: she cannot send (run dealora mail on the computer).",
    },
    "phone.today": {
        "zh-hant": "今天到現在：找到 {found} 家公司，調研 {researched} 家；首封開發信 {first} 封，跟進 {follow} 封；"
                   "收到回信 {replies} 封；約到 {demos} 家。",
        "zh": "今天到现在：找到 {found} 家公司，调研 {researched} 家；首封开发信 {first} 封，跟进 {follow} 封；"
              "收到回信 {replies} 封；约到 {demos} 家。",
        "en": "Today so far: companies found {found}, researched {researched}; first emails {first}, follow-ups "
              "{follow}; replies {replies}; meetings booked {demos}.",
    },
    "phone.no_decisions": {
        "zh-hant": "目前沒有等你決定的事。", "zh": "目前没有等你决定的事。", "en": "Nothing waits for your decision.",
    },
    "phone.more_decisions": {
        "zh-hant": "另外還有 {n} 件，在工作台裏看。", "zh": "另外还有 {n} 件，在工作台里看。",
        "en": "{n} more in the workbench.",
    },
    "phone.paused": {
        "zh-hant": "好的，她暫停了：手上這一輪做完就停，不再發信，也不開始新的工作。你的話她照樣回。/resume 讓她繼續。",
        "zh": "好的，她暂停了：手上这一轮做完就停，不再发信，也不开始新的工作。你的话她照样回。/resume 让她继续。",
        "en": "Paused: she stops after what she is doing now, sends no email and starts no new work. She still "
              "answers you. /resume lets her carry on.",
    },
    "phone.already_paused": {"zh-hant": "她已經暫停了。/resume 讓她繼續。", "zh": "她已经暂停了。/resume 让她继续。",
                                "en": "She is already paused. /resume lets her carry on."},
    "phone.resumed": {"zh-hant": "好的，她繼續工作了。", "zh": "好的，她继续工作了。", "en": "She is back at work."},
    "telegram.menu.status": {"zh-hant": "她在做甚麼", "zh": "她在做什么", "en": "What she is doing"},
    "telegram.menu.today": {"zh-hant": "今天的進展", "zh": "今天的进展", "en": "Today's progress"},
    "telegram.menu.decisions": {"zh-hant": "等你決定的事", "zh": "等你决定的事", "en": "What waits for your decision"},
    "telegram.menu.pause": {"zh-hant": "讓她暫停（只回你的話）", "zh": "让她暂停（只回你的话）", "en": "Pause her (she only answers you)"},
    "telegram.menu.resume": {"zh-hant": "讓她繼續", "zh": "让她继续", "en": "Let her carry on"},
    "telegram.menu.help": {"zh-hant": "怎麼用", "zh": "怎么用", "en": "How this works"},
    "phone.not_paused": {"zh-hant": "她本來就在工作。", "zh": "她本来就在工作。", "en": "She was not paused."},
    "spend.unpriced.title": {
        "zh-hant": "有個模型查不到價格", "zh": "有个模型查不到价格", "en": "A model has no known price",
    },
    "spend.unpriced.body": {
        "zh-hant": "她在用 {models}，查不到它的價格，所以每日花費上限管不住它的花費。"
                   "請執行 dealora model 填上它的價格，或者改成按 token 數量設上限。",
        "zh": "她在用 {models}，查不到它的价格，所以每日花费上限管不住它的花费。"
              "请运行 dealora model 填上它的价格，或者改成按 token 数量设上限。",
        "en": "She is using {models}, which has no known price, so the daily spending cap cannot hold it. "
              "Run dealora model to give it a price, or cap her by tokens instead.",
    },
}


def language(value: Any) -> str:
    return value if value in LANGUAGES else DEFAULT_LANGUAGE


def text(key: str, lang: Any, **values: Any) -> Any:
    entry = TEXT[key][language(lang)]
    return entry.format(**values) if isinstance(entry, str) else list(entry)
