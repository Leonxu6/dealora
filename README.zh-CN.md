<p align="center">
  <img src="docs/images/banner.svg" alt="Dealora：24 小时工作的 AI 销售员工" width="100%">
</p>

<p align="center">
  <b>一名 24 小时工作的 AI 销售员工。</b><br>
  她自己找出需要你产品的公司，调研、逐家写信、跟进、处理回信，再向你汇报。<br>
  你跟她说话，就像跟一位新同事说话。
</p>

<p align="center">
  <a href="https://github.com/Leonxu6/dealora/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Leonxu6/dealora/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue"></a>
  <a href="https://github.com/Leonxu6/dealora/releases"><img alt="Release" src="https://img.shields.io/github/v/release/Leonxu6/dealora?include_prereleases"></a>
  <img alt="macOS · Linux · Docker" src="https://img.shields.io/badge/runs%20on-macOS%20·%20Linux%20·%20Docker-555">
</p>

<p align="center">
  <a href="README.md">English</a> · 简体中文
</p>

<p align="center">
  <img src="docs/images/workbench.gif" alt="工作台：和 Dora 的对话、她手上的活、客户、邮件和请示" width="900">
</p>

## 是员工，不是工具

销售软件给你一个客户库、一套群发流程，活还是你自己干。Dealora 给你的是一个替你干活的人。

Dora 是一名员工：有岗位说明，有自己的办公桌和作息，也有老板，就是你。你把公司的情况告诉她一次，之后她自己安排工作，
派助手并行去调研公司、写第一封信，每封回信都亲自回，让每个客户都有下一步；只有需要你的时候才来找你：一份汇报，或者
一个附带她建议的请示。
她不用等你上线，也不下班。

<p align="center">
  <img src="docs/images/night-shift.zh-CN.gif" alt="像素风的办公室里的一个夜晚：Dora 找公司、调研其中一家、给它写信、回复一封回信，把一件要老板定的事留到早上放在他桌上" width="666"><br>
  <sub>示意动画：一个被加速的夜晚。里面的公司是虚构的；v0.1 里她的信发往模拟市场。</sub>
</p>

## Dora 的一天

| | |
|---|---|
| **09:00** | 昨晚复盘时排好的计划在日程上到点了：研究一个市场、调研几家公司、发一封跟进。 |
| **09:20** | 三个助手并行调研公司，找的是"需要"的证据（开了第二家店、在招采购、上了新产品线），而不只是"这家公司存在"。 |
| **11:00** | 第一封信发出去。每封只写给一家公司，用对方的语言，只提一个请求。 |
| **14:30** | 客户回信问"多少钱"。回信排到队列最前面，她手头这件事一做完就回复，并更新客户资料。 |
| **16:00** | 给你一个请示："两家咖啡馆想周六来试喝，都接吗？我建议都接；18:00 前没收到你的答复，我就改约周一。" |
| **18:00** | 每日复盘：做了什么、花了多少、学到什么（附依据），明天的计划已经排进她的日程。 |
| **整夜** | 回信随到随回，跟进到点就出现在她的日程上，什么都不用等你。 |

> **v0.1 在模拟市场里工作。** 她写信的每家公司背后都有一个隐藏的买家，按真实的时钟回复她，或者不理她。
> 在她碰真实邮箱之前，你可以完整地看她走一遍销售流程。接真实邮箱是下一阶段的事（见[路线图](#路线图)）。

## 你能得到什么

- **一次问答，配好一名为你公司工作的员工。** 卖什么、卖给谁、在哪里、可以如实对外说什么、希望客户先答应的第一步、
  她对你用什么语言。她的岗位说明、九个技能和公司资料都按你的回答生成。
- **一套她照着做的销售方法**，拆成九个技能：安排工作、按需求找公司、做市场研究、带证据调研公司、找对的联系人、写第一封信、
  处理回信、跟进、每日复盘。
- **老板用的工作台。** 和她的一个对话；她手上的活，用人话实时显示；客户、邮件、请示和她的工作日志。英文、简体、繁体三种界面。
- **一个可以练手的市场。** 买家画像来自她自己的调研，后续回信接着往来的进展走，按真实时钟到达。回复率故意调高，跑一天
  就能把每条分支都走到。
- **每日预算。** 按人民币算的每日上限，每分钟检查一次；过了上限不再派新助手，只有客户回信、你的消息和每日复盘还能进来。
- **一条命令安装**，支持 macOS 和 Linux；服务器和 Windows 用 Docker。

<p align="center">
  <img src="docs/images/workbench-desk.png" alt="老板桌上的一条请示：Dora 的问题、三个选项、她的建议、期限，以及没人回复时她会怎么做" width="900"><br>
  <sub>你桌上的一条请示：她的问题、几个选项、她的建议、期限，以及你不回复时她会怎么做。</sub>
</p>

<p align="center">
  <img src="docs/images/workbench-panels.png" alt="工作台的客户、邮件和日志三个标签页" width="900"><br>
  <sub>按阶段排好的客户、每一封来往邮件、她一天里的每一步。截自模拟市场里的一次实测，公司名都换过了。</sub>
</p>

## 快速开始

你需要一个 [DeepSeek API key](https://platform.deepseek.com/api_keys)。

```bash
curl -fsSL https://raw.githubusercontent.com/Leonxu6/dealora/main/install.sh | bash
```

安装程序把所有东西装进 `~/.dealora`，问你公司的情况（大约两分钟），然后启动她、打开她的工作台。之后：

```bash
dealora open      # 打开工作台（每次一个新的一次性登录链接）
dealora status    # 她今天做了什么、花了多少、有什么等你处理
dealora doctor    # 逐项检查安装
dealora stop      # 让她停下；dealora start 再启动
```

Docker（Linux 服务器、Windows）：

```bash
git clone https://github.com/Leonxu6/dealora && cd dealora
cp .env.example .env              # 填 DEEPSEEK_API_KEY 和工作台密码 DEALORA_PASSWORD
docker compose run --rm setup     # 告诉她你公司的情况
docker compose up -d dealora      # http://localhost:9120
```

[部署](docs/deployment.md) · [配置](docs/configuration.md) · [架构](docs/architecture.md)（英文）

## 工作原理

```mermaid
flowchart LR
    boss(["你<br/>工作台"])
    subgraph dealora["Dealora"]
        direction LR
        spine["Event Spine<br/>一条队列，优先级固定"]
        dora["Dora<br/>一条终身对话"]
        gov["Job Governor"]
        helpers["助手<br/>调研 · 找联系人 · 写信"]
        records[("业务记录<br/>客户 · 邮件 · 日程<br/>请示 · 工作单")]
        market["Synthetic Market<br/>隐藏的买家画像"]
    end
    boss <-- "汇报 · 请示 · 对话" --> dora
    spine -- "一次一个事件" --> dora
    dora -- "派活" --> gov --> helpers
    dora <--> records
    helpers <--> records
    records -- "发出的信" --> market
    market -- "签名的回信" --> spine
    runtime["agent 运行时"]
    dealora -.-> runtime
```

框里是 Dealora 加上去的部分。下面的 agent 运行时（Hermes Agent，MIT 协议，未改动）负责跑模型、工具、她的对话和助手本身。

## 工程亮点

把一个聊天模型变成一个能上班的人，要解决很多聊天机器人从来碰不到的问题。下面每一条都对应一个可以直接读的模块。

### Event Spine：员工是被世界叫醒的，不是被提示词叫醒的

语言模型只有被人说话时才会动。员工却要被各种事情叫醒：凌晨两点的客户回信、助手交回结果、日程到点、老板走进来，
或者一个小时什么都没发生。对话是单线程的，一跑就是几个星期；事件却是并发到达的；崩溃可能正好发生在"已交出"和
"已记录"之间；同一个事件喂两次，就是两封信。

系统发起的事（客户回信、日程到点、请示到期、助手出了问题、客户缺下一步、闲了一个小时）都变成事件，进入一条优先级
固定的队列。紧急的（客户回信、欠你的答复、被你打断的那件事）只要没有我们的在途事件就立刻送进去，排在她当前这一轮
后面；例行的等她空下来再送。你的消息和助手交回的结果直接经运行时进来，例行事件会等它们。每次交付带一个由（实例、事件、第几次尝试）算出来的编号，运行时同一编号
绝不执行两次；调度器每 10 秒把在途事件和运行时自己的准入记录对一遍账：没正常结束的一轮带着"先查清做到哪一步"的
说明重试，崩溃时丢掉的一轮被确认掉，让对话继续往下走。→ [`scheduler.py`](plugin/dealora/scheduler.py) ·
[`inbox.py`](plugin/dealora/inbox.py)

### Next-Step Invariant：提示词是建议，不变量才是保证

在提示词里写"记得安排跟进"，大多数时候管用。Dealora 把它变成系统检查的规则：她手上每一家在跟的公司，都必须
有下一步（一条提醒、一件在跑的活、一个排队的事件，或一个没结的请示）。一轮结束时立刻检查这一轮碰过的公司，另外每五分钟
全部扫一遍；缺下一步的公司变成一个事件交给她，提醒两次还没有，就作为请示转给你。发信也是同样的思路：查重和写入在同一个
SQLite 写事务里完成，两个助手抢着发、或者事件被重喂，第一封信也只会有一封。→
[`scheduler.py`](plugin/dealora/scheduler.py) · [`store.py`](plugin/dealora/store.py)

### Job Governor：子 agent 就是一张空白支票

她把活交给助手时，调用在执行前就被拦下：一次塞好几件活、已经有三个助手在外面、点名的技能不存在、或者今天的预算花完了，
一律拒绝。否则就立一张工作单：助手拿到自己的规矩和简报里点名的那个技能的全文，必须按固定格式交回结果（状态和做了什么，
再加上发现了什么、改了什么、建议的下一步），由运行时校验。助手不能动她的日程，不能向你提问，也不能再派自己的助手。
跑太久、失败或者在重启中丢掉的助手会变成一个事件交给她，结果都归档到对应的工作单上。
→ [`delegation.py`](plugin/dealora/delegation.py) · [`hooks.py`](plugin/dealora/hooks.py)

### Purpose Channel：每一步都自己说明为什么

你该看到的是"查這家咖啡館有沒有在招咖啡師"，而不是 `web_search(...)`。模型拿到的工具定义里多了一个必填的 `purpose`
参数，工具执行前再把它拿掉，所以没有哪个工具知道它存在过。这段说明用你的语言写成，每次请求都一模一样地加上：写回来的
说明跟着你的语言走，模型服务商的提示缓存也照样命中。→ [`purpose.py`](plugin/dealora/purpose.py)

### Boss Protocol：你永远不是卡脖子的那个人

她在对话里写给你的话，你看到之前会先清理一遍：内部编号被去掉，回复里附上她派出的活、她的汇报和她的请示的卡片。她向你
提的请示必须带齐至少两个选项、她的建议、截止时间，以及你不回复时她会采取的默认做法，缺一样就被退回。到了截止时间，
系统通知她，她照默认做法去做。
→ [`tools.py`](plugin/dealora/tools.py) · [`scrub.py`](plugin/dealora/scrub.py)

### 恢复与自检：宁可大声报错，也不闭着眼干

插件启动时检查调度器依赖的运行时接口和会话库字段。缺了哪一样，调度器就一个事件也不喂，不闭着眼干，`dealora doctor`
会说清楚哪里不对。被崩溃截断的一轮会被确认掉，对应的事件重试；被崩溃打断的你的消息，会重新放回她面前；你发消息
打断的那件事，会以"接着做"的事件回到她手上。
→ [`hermes_bridge.py`](plugin/dealora/hermes_bridge.py)

### 花费管控与护栏

每日预算每分钟从运行时自己记录的每个对话的花费里读一次。过了上限，新派的助手一律拒绝，队列只放客户回信、你的消息和
每日复盘；已经在跑的活可以做完，所以一天的花费可能略超一点。（模拟买家自己调用模型的花费不算在内。）对她和每一个
助手，工具调用的入口有一道检查：命令行、代码和文件路径只要碰到业务库、运行时自己的数据库、它的命令行或密钥文件，
就拒绝，每次拒绝都记日志；检查本身出错，调用同样拒绝。这是按模式匹配的检查，不是沙箱。运行时判定为危险的命令一律
不执行：工作台当场拒绝。→ [`guards.py`](plugin/dealora/guards.py)

### 把一套销售方法编译成技能

[九个技能](employee/skills)把销售打法变成她和助手照着执行的流程：按公司表现出来的需求去找，而不是按行业代码；带证据调研，
每条事实注明出处；用买家的语言写信，只提一个请求；读懂回信的意图并把对话接下去；复盘时每条经验都写上依据。
她的[岗位说明](employee/SOUL.md)读起来像一份劳动合同：身份、底线，以及怎么向老板汇报。

### 一次问答，一名员工

[`onboard.py`](employee/onboard.py) 按你的公司资料生成岗位说明、技能和公司笔记，地区包补上只在某个市场管用的门路（第一个是香港）。
模板里有谁都没定义的占位符，渲染直接停下，错字永远到不了她的提示词里；你或她改过的文件永远不会被覆盖，新版本放进
`employee/pending/` 等你对照。[`setup.sh`](employee/setup.sh) 再一遍把整个员工配好，可以反复运行。

### Synthetic Market（模拟市场）

不能拿真实客户做 A/B 测试，所以 Dealora 自带一个市场。她写信的每家公司都有一个根据她自己的调研生成的隐藏画像。十家里有六家不理第一封信，
每次跟进还能从中赢回 15% 的回复；往来开始以后，买家的下一步取决于上一封回信的意图，每个买家最多写四封。回复率故意
调高，跑一天就能把每条分支都走到。回信在 10 到 120 分钟后，以 HMAC 签名的 webhook 到达：真实回信以后也打算走这扇门。→ [`buyer_sim.py`](simulator/buyer_sim.py)

### 工作台

把一个开发者用的 agent 应用改成老板的办公桌：在一个开源桌面应用之上做了 6,900 行的产品外壳（50 个文件，另有 1,600 行
测试），另外对它的 45 个文件打了补丁（+588/−178 行），几乎全部挂在同一个开关后面。上游迭代很快；升级到它的下一个版本，只是把一个补丁
重新套一遍。→ [`workbench/`](workbench)

**数字：** 20 个工具 · 9 个生命周期 hook · 2 个中间件 · 24 个工作台 RPC · 337 个测试（Python 253 个，TypeScript 84 个）。

## 成本与安全

- **成本。** 她用 DeepSeek 思考。我们在全新环境里的整轮实测，连模拟买家在内一共约 ¥2.7：一份市场研究，找到 18 家
  公司，有据调研 8 家，发出 6 封信，处理 4 封回信，答复 3 次请示，约成一次试饮，中途还强制崩溃了两次。默认每日上限
  ¥10，一条命令就能改（见[配置](docs/configuration.md#her-settings)）。
- **记录在你自己手里。** 所有东西都在你电脑的 `~/.dealora` 里（或你的 Docker 卷里）。她读写的内容会作为提示词发给
  DeepSeek，用任何托管模型都是这样。API key 存在她 profile 的 `.env` 里（用 Docker 时，启动用的那个 `.env` 里也有）。
- **v0.1 不发真实邮件。** 她的信只会进模拟市场。
- **护栏**如上。运行时判定为危险的命令一律拒绝：工作台开着就当场拒绝，没开着就在 30 秒后拒绝。

## 路线图

- **第二阶段：** 接真实邮箱（SMTP/IMAP、Gmail、Microsoft 365），哪些信要你先批由你定；联系你的渠道（WhatsApp Business、
  Telegram、Slack、邮件日报）；可替换的线索数据服务；英文版的岗位说明和技能。
- **第三阶段：** 多名员工，销售之外的岗位，彼此交接工作；为团队提供云端托管。

## 常见问题

**她会发真实邮件吗？** v0.1 不会。她在模拟市场里工作，你可以放心地看她完整走一遍。

**支持哪些模型？** 这个版本用 DeepSeek 测过。运行时支持的其他模型服务也能配，但还没测。

**能改她的工作方式吗？** 能。直接改她 profile 里的岗位说明或任何一个技能；重新运行 setup 会保留你的修改。见[配置](docs/configuration.md)。

**Windows 能用吗？** 用 Docker 或 WSL。

**为什么叫 Dora？** 她是 Dealora 自己的销售员工。改名的设置已经在计划里。

## 参与贡献

欢迎提 issue 和 pull request，见 [CONTRIBUTING.md](CONTRIBUTING.md)。安全问题请按 [SECURITY.md](SECURITY.md) 私下报告。

## 致谢

Dealora 运行在 Nous Research 的 [Hermes Agent](https://github.com/NousResearch/hermes-agent)（MIT 协议）之上，未做改动；
工作台建在 Hermes Desktop 之上。感谢所有为它付出的人。

## 许可证

[Apache-2.0](LICENSE)。工作台补丁及其作用的上游代码适用上游的 MIT 协议（[workbench/LICENSE-HERMES](workbench/LICENSE-HERMES)），详见 [NOTICE](NOTICE)。
