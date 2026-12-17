"""Tool schemas: what the employee's model reads. Written in Chinese, for a Chinese-speaking model."""

from .store import REPLY_INTENTS, STAGES

# Tools a sub-agent must not call: only Dora edits the agenda and talks to the boss (enforced in the hooks).
DORA_ONLY = ("agenda_add", "agenda_cancel", "agenda_reschedule", "decision_ask", "decision_resolve", "answer_later",
             "report_to_boss")
REPORT_KINDS = ("notice", "completion", "daily", "weekly")

_STAGES = list(STAGES)
_INTENTS = list(REPLY_INTENTS)

_COMPANY_REF = {
    "type": "string",
    "description": "公司：客户库里的 id、代号（slug）或完整名称。",
}
_STAGE_HELP = ("new 待调研；researched 已调研；needs_contact 待补联系方式；emailed 已发信；replied 已回复；"
               "demo_booked 约到演示；parked 暂缓，先不处理；closed 结案。")
_DUE_AT = {
    "type": "string",
    "description": "到点时间，ISO-8601，例如 2026-12-04T09:30；不带时区就按当地时间（[系统状态] 里的时区）。和 in_hours 二选一。",
}
_IN_HOURS = {
    "type": "number",
    "description": "从现在起多少小时后，可以是小数，例如 0.5、48。和 due_at 二选一。",
}

# ---------------------------------------------------------------- companies

COMPANY_ADD = {
    "name": "company_add",
    "description": (
        "把一家新公司加进客户库，阶段是 new（待调研）。返回存下的记录；同名或同网站的公司已经在库里时，"
        "返回已有的那条并带 already_exists=true，不会重复添加。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "公司名，按它官网上的写法。"},
            "website": {"type": "string", "description": "官网首页网址。"},
            "industry": {"type": "string", "description": "行业。"},
            "location": {"type": "string", "description": "所在地，例如 'Kwun Tong, Hong Kong'、'Jurong, Singapore'。"},
            "need": {"type": "string", "description": "一句话：它为什么可能缺客户，要有依据。"},
            "evidence": {"type": "string", "description": "你看到的迹象，带来源网址。"},
            "source": {"type": "string", "description": "怎么找到它的：搜索词、名录或文章网址。"},
        },
        "required": ["name"],
    },
}

COMPANY_UPDATE = {
    "name": "company_update",
    "description": (
        "更新客户库里一家公司的资料：阶段、是否合适、需求、依据、联系人、笔记路径、结案原因。只改你传的字段，"
        "返回更新后的记录。把阶段改成 closed 必须写 close_reason，系统会同时取消这家公司还没做完的日程。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "company": _COMPANY_REF,
            "stage": {"type": "string", "enum": _STAGES, "description": "阶段：" + _STAGE_HELP},
            "fit": {"type": "string", "enum": ["yes", "no", "unsure"], "description": "是不是合适的客户。"},
            "need": {"type": "string", "description": "一句话：它为什么可能缺客户。"},
            "evidence": {"type": "string", "description": "依据，带来源网址。"},
            "industry": {"type": "string"},
            "location": {"type": "string"},
            "website": {"type": "string"},
            "contact_name": {"type": "string"},
            "contact_role": {"type": "string"},
            "contact_email": {"type": "string"},
            "contact_source": {"type": "string", "description": "公开登出这个联系方式的网址。"},
            "contact_attempts": {"type": "integer", "description": "已经找过几次联系方式。"},
            "notes_path": {"type": "string", "description": "这家公司调研笔记文件的路径。笔记就写在 company_add / company_get 返回的 notes_file 那个路径，写完把同一个路径填到这里。"},
            "close_reason": {"type": "string", "description": "结案原因。"},
            "do_not_contact": {"type": "boolean", "description": "对方要求不再联系时设为 true。"},
        },
        "required": ["company"],
    },
}

COMPANY_GET = {
    "name": "company_get",
    "description": (
        "看一家公司的全部情况：资料（company）、最近的变动记录（history）、邮件往来（emails）、还没做完的日程"
        "（agenda）、最近 5 张派工单（work_orders）。动一家公司之前先用它看清现状。"
    ),
    "parameters": {"type": "object", "properties": {"company": _COMPANY_REF}, "required": ["company"]},
}

COMPANY_LIST = {
    "name": "company_list",
    "description": "列出客户库里的公司，可以按阶段或关键词筛选。返回公司列表（companies）和每个阶段的数量（counts）。",
    "parameters": {
        "type": "object",
        "properties": {
            "stage": {"type": "string", "enum": _STAGES, "description": "只看这个阶段：" + _STAGE_HELP},
            "query": {"type": "string", "description": "关键词，匹配名称、行业、需求或网站。"},
            "limit": {"type": "integer", "description": "最多返回几家，默认 30。"},
        },
    },
}

# ---------------------------------------------------------------- email

EMAIL_SEND = {
    "name": "email_send",
    "description": (
        "给一家公司的联系人发邮件：从老板的邮箱、以老板的名义发出，系统在信末加上老板的签名。kind：first 是第一次联系，"
        "每家公司只能发一封；follow_up 是对方没回、再跟进（接在你上一封信的线程里）；reply 是回复对方最新的来信，每封来信只能回一次"
        "（回过以后还要补发，用 follow_up）。只在工作日 9:00–18:00（你的时区）发，第一封每天有上限，跟进和回信不算。"
        "发出后系统会自动排一条“到期没回就跟进”的日程，对方回信时自动取消，不用自己再排。公司要求过不再联系、地址退过信、"
        "重复发送时会被拒绝；邮件服务器拒收或连不上时也会说明原因，那封不算发过。返回邮件编号（email_id）和自动排的跟进日程（follow_up）。"
        "现在不能发（不在工作时间、首封到了上限）的信，系统会原样存成草稿并返回草稿编号；到时用 draft 原样发出，不要重写。"
        "要么填 draft 发存好的草稿，要么把 kind、subject、body 都填上发一封新信。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "company": _COMPANY_REF,
            "subject": {"type": "string", "description": "邮件主题。发存好的草稿时不填。"},
            "body": {"type": "string", "description": "纯文本正文，用老板的口吻写；不写落款和签名，系统会加上老板的签名。发存好的草稿时不填。"},
            "kind": {"type": "string", "enum": ["first", "follow_up", "reply"], "description": "不发草稿时必填。"},
            "to": {"type": "string", "description": "收件地址，只填一个；不写的话，回信回给对方指定的回复地址或发件人，其他用这家公司的 contact_email。"},
            "draft": {"type": "integer", "description": (
                "发出一封存好的草稿（编号见 company_get 的 drafts）：只填 company 和 draft，存好的主题、正文、收件人原样发出。"
                "确实要改时才同时填改好的 subject、body。")},
        },
        "required": ["company"],
    },
}

EMAIL_INBOX = {
    "name": "email_inbox",
    "description": "列出收到的邮件，默认只列还没处理的。返回每封的编号、公司、发件人、主题、正文和状态。",
    "parameters": {
        "type": "object",
        "properties": {"include_handled": {"type": "boolean", "description": "连处理过的也列出来，默认 false。"}},
    },
}

EMAIL_THREAD = {
    "name": "email_thread",
    "description": "一家公司的全部邮件往来，从早到晚。回信或跟进之前先读它。",
    "parameters": {"type": "object", "properties": {"company": _COMPANY_REF}, "required": ["company"]},
}

EMAIL_MARK_HANDLED = {
    "name": "email_mark_handled",
    "description": (
        "处理完一封来信后，记下你判断的对方意图。unsubscribe 会把公司标成不再联系并结案，同时取消它的日程；"
        "meeting_agreed 会把阶段改成 demo_booked 并取消跟进日程；其他意图把还在 emailed 或更早阶段的公司改成 "
        "replied。返回更新后的公司记录。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "email_id": {"type": "integer", "description": "来信的编号。"},
            "intent": {
                "type": "string", "enum": _INTENTS,
                "description": ("对方的意图：interested 有兴趣；meeting_agreed 同意了见面时间；timing 现在不是时候；"
                                "price 问价格或嫌贵；wrong_person 找错人；has_solution 已经有方案；"
                                "not_interested 没兴趣；unsubscribe 要求不再联系；auto_reply 自动回复。"),
            },
        },
        "required": ["email_id", "intent"],
    },
}

# ---------------------------------------------------------------- agenda

AGENDA_ADD = {
    "name": "agenda_add",
    "description": (
        "给自己排一条日程：到点时系统会提醒你，由你决定自己做还是派给子 agent。用来给公司留下一步，或者记下"
        "任何以后要做的事，不要只记在脑子里。due_at 和 in_hours 必须给一个，且只能给一个，不能排在过去。写了"
        "company 就同时记成这家公司的下一步。返回这条日程（reminder）；已有相同的日程时不会重复添加。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "到点要做什么，例如“给 ABC Logistics 找联系人”。"},
            "due_at": _DUE_AT,
            "in_hours": _IN_HOURS,
            "company": _COMPANY_REF,
            "note": {"type": "string", "description": "到时候用得上的背景：现在的情况、做到什么算完成。"},
            "skill": {"type": "string", "description": "到时候建议用的技能，例如 research-company、find-contact。"},
        },
        "required": ["title"],
    },
}

AGENDA_CANCEL = {
    "name": "agenda_cancel",
    "description": (
        "取消一条已经没有意义的日程：重复了，或者情况变了（比如公司已经约到演示，还留着跟进）。必须写原因。"
        "返回这条日程的最新状态。只是现在不合适做的，用 agenda_reschedule 改期。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "id": {"type": "integer", "description": "日程编号。"},
            "reason": {"type": "string", "description": "为什么不需要了。"},
        },
        "required": ["id", "reason"],
    },
}

AGENDA_RESCHEDULE = {
    "name": "agenda_reschedule",
    "description": (
        "把一条还没做完的日程改到新的时间，标题、说明和关联的公司都不变。不要用取消再新建来改时间。"
        "due_at 和 in_hours 必须给一个，且只能给一个。返回改期后的日程（reminder）。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "id": {"type": "integer", "description": "日程编号。"},
            "due_at": _DUE_AT,
            "in_hours": _IN_HOURS,
            "note": {"type": "string", "description": "为什么改期，会追加到这条日程的说明里。"},
        },
        "required": ["id"],
    },
}

AGENDA_LIST = {
    "name": "agenda_list",
    "description": (
        "看还没做完的日程，分三组：已到点（overdue）、今天还有（today）、以后（later）。带 handed=true 的已经作为"
        "“日程到点”事件交给你了，不用另外处理。还返回现在的当地时间（now）和全部日程的总数（counts，不受 company "
        "筛选影响）。排新日程前先用它看有没有重复、时间挤不挤。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "company": {"type": "string", "description": "只看这一家公司的日程：id、代号或完整名称。"},
            "days": {"type": "integer", "description": "later 这一组看未来几天，默认 7；更远的只给数量（later_not_shown）。"},
        },
    },
}

# ---------------------------------------------------------------- waiting for the boss

DECISION_ASK = {
    "name": "decision_ask",
    "description": (
        "向老板请示：遇到只有老板能决定的事时用。请示会作为一张卡片出现在老板的工作台上，并留在「待你決定」里，"
        "内容直接给老板看：用 [系统状态] 写明的对老板用语，不写编号、工具名、阶段代码，公司写名字。"
        "每条请示都要带齐四样：可选的方案（options）、你的建议（recommendation）、期限（deadline_at 或 "
        "deadline_in_hours）、到期没人回答时你会怎么做（default_action）。请示以后不用在对话里把内容再说一遍，"
        "继续做别的事，不要停下来等。期限到了老板还没回答，系统会提醒你按 default_action 去办。"
        "返回编号（decision_id）和下一步提示（next）。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "要老板决定什么，一句话，不超过 30 个字。"},
            "detail": {"type": "string", "description": "背景：发生了什么、为什么需要老板来定。短句，三五行以内。"},
            "options": {"type": "array", "items": {"type": "string"},
                        "description": "可选的方案，两到四个，每个一句话，老板点一下就能选。例：[\"同意對方提出的週五下午\", \"改約下週一\"]。"},
            "recommendation": {"type": "string", "description": "你的建议：选哪个方案，一句话说明理由。"},
            "deadline_at": {"type": "string", "description": "最晚什么时候要有答复，ISO-8601，例如 2026-12-05T12:00；不带时区就按当地时间（[系统状态] 里的时区）。和 deadline_in_hours 二选一。"},
            "deadline_in_hours": {"type": "number", "description": "从现在起多少小时内要有答复，例如 4、24。和 deadline_at 二选一。"},
            "default_action": {"type": "string", "description": "到期没人回答时你会怎么做，一句话。要是最稳妥、事后还能改的做法。"},
            "company": _COMPANY_REF,
        },
        "required": ["title", "detail", "options", "recommendation", "default_action"],
    },
}

REPORT_TO_BOSS = {
    "name": "report_to_boss",
    "description": (
        "向老板汇报。汇报会作为一张卡片出现在老板的工作台上（以后也会发到他的手机），内容直接给老板看："
        "用 [系统状态] 写明的对老板用语，结论先行，带上对照目标的数字，不写编号、工具名、阶段代码，公司写名字。"
        "kind：notice 即时通报（老板应该马上知道的事：客户回信、约到演示、坏消息）；completion 完成汇报（一项工作做完了："
        "找到多少家、每家了解到什么、学到了什么）；daily 每日汇报；weekly 每周汇报（周五，和当天的每日汇报合成一份）。"
        "需要老板拍板的事不用它，用 decision_ask。一件事一条完整的汇报；汇报过的内容不用在对话里再说一遍。"
        "返回汇报编号（report_id）。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": list(REPORT_KINDS)},
            "title": {"type": "string", "description": "结论，一句话，不超过 30 个字。例：「Brightway 同意週五 15:00 線上會面」。"},
            "body": {"type": "string", "description": (
                "正文，短句分段。先讲结果和数字，再讲学到了什么，最后讲接下来做什么；"
                "没有要老板决定的事就明说“沒有需要你決定的事”。")},
            "company": _COMPANY_REF,
            "work_order": {"type": "string", "description": "完成汇报对应的那项工作的编号（t_ 开头）；不是针对某一项工作就不写，每日汇报和每周汇报不写。"},
        },
        "required": ["kind", "title", "body"],
    },
}

DECISION_RESOLVE = {
    "name": "decision_resolve",
    "description": "老板在对话里答复以后，用它把决定记到对应的那条“等老板决定”上，然后按决定去执行。返回这条记录。",
    "parameters": {
        "type": "object",
        "properties": {
            "id": {"type": "integer", "description": "等老板决定的编号，decision_ask 或 decision_list 给出的。"},
            "answer": {"type": "string", "description": "老板的决定，照他的意思写清楚。"},
        },
        "required": ["id", "answer"],
    },
}

DECISION_LIST = {
    "name": "decision_list",
    "description": "列出等老板决定的事，默认只列老板还没答复的。老板答复时用它找到对应的编号。",
    "parameters": {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["pending", "resolved", "cancelled", "all"],
                       "description": "pending 还没答复（默认）；resolved 已有决定；cancelled 已作废；all 全部。"},
        },
    },
}

ANSWER_LATER = {
    "name": "answer_later",
    "description": (
        "你正在做事时老板问了一个一两句话答不完的问题：先在对话里说一声做完手头的事再回，然后调用它把问题记下来，"
        "接着做手头的事。这一轮结束后系统会提醒你回答。返回问题编号（question_id）和下一步提示（next）。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "question": {"type": "string", "description": "老板问了什么，尽量用原话。"},
            "doing": {"type": "string", "description": "你手头正在做什么。"},
        },
        "required": ["question"],
    },
}

# ---------------------------------------------------------------- work orders and the work log

WORK_ORDER_LIST = {
    "name": "work_order_list",
    "description": (
        "列出派工单：你用 delegate_task 派给子 agent 的每件事，系统都记了一张。返回最近 50 张的编号、目标、公司、"
        "技能、状态、派出和结束时间。要看交代全文和结果用 work_order_get。"
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "status": {"type": "string", "enum": ["running", "done", "partial", "failed", "lost"],
                       "description": "running 在跑；done 完成；partial 部分完成；failed 失败；lost 中断，没有交回结果。"},
            "company": {"type": "string", "description": "只看这一家公司的派工单：id、代号或完整名称。"},
        },
    },
}

WORK_ORDER_GET = {
    "name": "work_order_get",
    "description": (
        "看一张派工单的全部内容：你当时的交代（brief）、状态、子 agent 交回的结果（result；没按格式交回时是原文 "
        "result_raw）、它用过的工具（tools）、它的会话号（child_session）和耗时（duration_ms）。"
    ),
    "parameters": {
        "type": "object",
        "properties": {"id": {"type": "string", "description": "派工单编号，例如 t_1a2b3c4d。"}},
        "required": ["id"],
    },
}

WORKLOG_GET = {
    "name": "worklog_get",
    "description": (
        "读某一天的工作日志（系统自动记的，markdown）：处理了哪些事件、派了哪些活和结果、收发的邮件、公司阶段的"
        "变化、日程和等老板决定的变动、当天花费、出过的问题。做每日复盘或老板问那天干了什么时用。"
    ),
    "parameters": {
        "type": "object",
        "properties": {"date": {"type": "string", "description": "哪一天，YYYY-MM-DD；不写就是今天。"}},
    },
}

ALL = [COMPANY_ADD, COMPANY_UPDATE, COMPANY_GET, COMPANY_LIST, EMAIL_SEND, EMAIL_INBOX, EMAIL_THREAD,
       EMAIL_MARK_HANDLED, AGENDA_ADD, AGENDA_CANCEL, AGENDA_RESCHEDULE, AGENDA_LIST, DECISION_ASK,
       DECISION_RESOLVE, DECISION_LIST, REPORT_TO_BOSS, ANSWER_LATER, WORK_ORDER_LIST, WORK_ORDER_GET, WORKLOG_GET]
