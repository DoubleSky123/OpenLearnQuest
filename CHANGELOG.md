# 改动记录

这里记下这个项目的每一次改动，包括代码、题目内容、研究和文档，最新的放在最上面。用白话写，以后回来看时不用翻代码或 git 就能知道做过什么、为什么、还剩什么。

- **怎么读**：每次开始工作前，先读最上面几条。
- **怎么写**：每次改动后，在最上面加一条，写清日期、做了什么、为什么、改在哪里、还剩什么。
- **相关文件**：代码层面的待修问题在 [TODOS.md](TODOS.md)，项目规则在 [CLAUDE.md](CLAUDE.md)。
- **只在本地的文件**：`docs/` 被 gitignore，只有 `docs/tutor-agent/` 里的 `TA*.md` 和 `engineering/teaching-reference-en.md` 进 Git。其他设计文档、论文稿、文献表都只在本机上，这里只记录它们的路径。

---

## 2026-12-26 · 平时测试只用 localhost:5173，换账号就换组

以前试 TA6.6 要另外开演示的服务器和端口。现在平时用的 5173 和 8001 就是完整的 TA6.6，两组共用同一个前端、后端和数据库。用的都是已有的开关和 `TeachingAssignment`，没有加新的机制。

**改了什么**：
- **本机设置**（`backend/.env`，不进 Git）：先找起点、开放地图，模型打开。代码里的默认值没有动，别的环境还是不开。
- **账号**：个人账号改成 Group B（`agent_memory`），结束了一节 12 月 23 日开的、还没答过题的旧练习，记录留着。已有的测试账号本来就是 Group A（`rule`），没有动。新账号默认 Group A。
- **数据库**：本机少一次迁移（`c3f1a9d27e44`），一开始上课就报错，已经补上。
- **修了一处**：`teaching_tool.py decisions` 的输出存进文件或接到别的命令时，遇到箭头符号会中断。
- **说明**：`README.md`、`backend/.env.example`（例子里模型是关的）、`.claude/skills/dev/SKILL.md`。演示脚本还在，想用再用。

**怎么验证的**（没有付费调用）：在 5173 和 8001 上用临时账号走两组，模型请求只发到本机的假服务。模型关：两组都是 0 次，Group B 记着 `model_off`。模型开：Group A 0 次，Group B 3 次，请求里带着起点结果、学习片段和误解猜测。24 项全过，相关后端测试 577 项通过。临时账号都删了。

**还剩什么**：
- 真的模型还没有试过，由用户自己试。
- `TUTOR_AGENT_MODEL=off` 只管 Mira 的课。旧的 AI 功能（比如 Competitive 模式的 tutor）另外调用模型。
- 题目和文字还是没审过的草稿，不要给学生打开。

## 2026-12-26 · 改好 Codex 查出的三处，准备好自己动手试的演示（TA6.6 Phase B 到 D）

Codex 独立复查了 Phase B、C、D，主要功能通过，另外查出三处。都改了。两个开关还是默认不开。

**改了什么**：
- **学习档案的空组不再说学生怎样**。以前全部答对的人，会在空的 "Needs practice" 下面看到"你有两道以上没答对"；全部答错的人，会在空的 "Demonstrated here" 下面看到夸奖。现在空组只有标题和一句中性的话。只有一次 "Not sure" 的情况，"Worth checking" 的说明也写上了。
- **学生看到了什么讲解，按当时那一页记**。以前收到"档案显示了"的消息时，服务器按那一刻的状态重新推算。学生明明没看到讲解，也可能记成看过。
- **学生听没听建议，只认服务器真的给过的建议**。以前页面发来一个编的编号，只要样子对，就会记成"建议了，学生也听了"。现在记成"不知道"。真的旧建议照样认。

**怎么做的**：服务器给每一页地图和档案附一张签过名的"回执"，写着这一页说了什么、什么时候读的。页面把回执原样送回来，服务器只按回执记。读页面还是不写数据库，也没有新的表。

**独立检查又找出的**：
- KC03 的一句"你做到了什么"等于直接讲了规则，正在做检查时也看得到，换了说法。
- "没听建议"分不清 Mira 当时是不是真的在建议，现在多记一项 Mira 那时在说什么。
- 建议的操作变了还算"一样"，改了。

**演示**：`backend/ta66_demo.py start` 一条命令开 Group A 和 Group B，有四个编好的学生。它用自己的两个数据库，不改 `.env`，不调用模型，停掉就恢复原样。说明在 `docs/tutor-agent/TA6.6-demo.md`。

**改在哪里**：
- 后端：新的 `backend/app/services/teaching/receipts.py`，改了同一文件夹的 `orchestrator.py`、`learning_path.py`、`placement_report.py`、`contracts.py`、`events.py`、`policies.py`，还有 `placement_report.v1.json`、`teaching_tool.py`（导出时回执的编号也换掉）。
- 前端：`LearningProfile.jsx`、`LearningMap.jsx`、`learningPath.js`、`opener.js`、`useOpenRun.js`、`teachingApi.js`，`vite.config.js` 多了一个给演示用的缓存位置。
- 说明：`teaching-reference-en.md`、`.claude/rules/teaching.md`、`.claude/skills/dev/SKILL.md`。只在本机：实施记录、浏览器走查脚本、给老师的表（改了 4 句）、截图 `docs/tutor-agent/screenshots/ta6.6-cd-fix/`。
- 版本：`path2`、`rc1`、策略 `ta6.6-2026-12-26.10`。

**怎么验证的**（全是编的学生，没有调用付费模型）：
- 后端 2374 通过、1 跳过、0 失败，在没有 `.env` 的干净目录里跑的。前端 464 通过，打包和改过的文件的 lint 通过。
- 真实 Postgres 上 56 项全过，多了"确认档案的同时检查结束"、"同时题目作废"这些抢时间的情况。
- 真的浏览器里：Group A 220、Group B 220、开关轮着关和开 34，全过。六种学生的档案在电脑和手机宽度上都看过。
- 演示的四个学生两组都照说明点了一遍，28 项全过。

**还剩什么**：
- 回执能证明服务器给过这一页，不能证明学生真的看了，这一点还是听浏览器的。
- 判断"自己做对"的规则还没读这些记录，要到 Phase F 接上。
- 题目、规则和页面上的话还是没审过的草稿，不要给学生打开。
- 下一步：用户和 Codex 用演示走一遍。Phase E 没有开始。

## 2026-12-25 · 定位以后看到学习档案，五个单元都能直接进：做完了，默认不开（TA6.6 Phase C、D）

新的页面有两个开关，默认都关着。关着的时候，正常使用看到的没有变，例外写在下面。

**Phase C，学习档案**：
- **定位有页面了**：首屏三个选择（找起点、先看例子、直接选单元），一题一屏，能暂停、离开再回来，也能提前结束。页面上不出现对错，不计分，不限时。
- **做完看到 "Your learning profile"**：分四组写，这里自己做对了、要练、值得再看、没测到。大多数都写着几道题、对了几道。五个单元各看了几题也写着。最后建议一个起点，并说明为什么。
- **有一次没答对，就不会写成"做对了"**。一对一错写"值得再看"，老师演示的例子就是这样。用过帮助、选了 "Not sure"、跳过，都分开写。
- **每次打开都重新算**，后来作废的题会拿掉。随时能从地图上再看。

**Phase D，学习地图**：
- **五个单元都能直接进**，新账号和跳过定位的人都可以。在哪里开由服务器决定。
- **四样东西分开写**：能不能进、建议从哪开始、做完多少、检查过没有，互相不代替。
- **不替学生决定**。选别的单元不再劝，只记下来。
- **打开别的东西会关掉没做完的课，所以先问**，说清楚会怎样。按了"是"才关，做完的和用过的帮助都留着。
- **刷新、返回、两个标签页都不会丢东西**，也不会多出一道题。
- 比赛模式、旧游戏、按顺序的课、课堂研究，还是原来的限制。没有用"全部解锁"的设置。

**为什么**：以前只能从 Unit 1 开始，Phase B 找到了起点，学生却看不到结果，建议的单元也点不进去。

**改在哪里**：
- 后端 `backend/app/services/teaching/`：新的 `placement_report.py`（档案）、`learning_path.py`（地图和建议），改了 `course.py`、`orchestrator.py` 等。档案的话和建议的顺序在 `app/data/teaching/placement_report.v1.json`，老师可以改。
- `backend/app/services/curriculum.py`：前面每一个单元都做完，下一个才开。以前只看前一个，学生在开放的地图上先做完 Unit 3，比赛模式会提早打开 Unit 4。按顺序做的人没有差别。
- 前端 `frontend/src/components/teaching/`：新的 `LearningMap.jsx`、`LearningProfile.jsx`、`PlacementSession.jsx`、`ConfirmDialog.jsx`、`opener.js` 等。改了 `App.jsx`、`UnitPath.jsx`。
- 两个开关都关着时也有的改动：打开得慢会写 "Loading…"，页面没下载到会说明并能再试（以前是整页空白），第一次没问到服务器会再问两次，旧一点的浏览器也能打开课，上课时登录过期会请学生重新登录。服务器这边，两个标签页同时开两个单元，各拿各的。
- 开关：`TUTOR_AGENT_PLACEMENT=first` 和 `TUTOR_AGENT_MAP=open`，两个一起开才是完整的。
- 说明：`docs/tutor-agent/engineering/teaching-reference-en.md`、`CLAUDE.md`、`.claude/rules/`。只在本机：`ta6.6-implementation-log.md` 的 Phase C、D 一节，`tutor-agent-runbook-zh.md` 的开和关，截图 `docs/tutor-agent/screenshots/ta6.6-cd/`，浏览器走查的脚本 `docs/tutor-agent/evaluation/ta6.6-browser-walks/`，给老师的表 `docs/tutor-agent/evaluation/ta6.6-lines-check.xlsx`。

**怎么验证的**（全是编的学生，没有调用付费模型）：
- 后端全量 2339 通过、1 跳过、0 失败，在没有 `.env` 的干净导出目录里跑的。前端 462 通过，打包通过。真实 Postgres 上 53 项全过。
- 定位里对、错、跳过的每一条路都走过，7,858 条，没有一条把没答对的写成"做对了"。
- 在真的浏览器里走了 344 项，两组都走，电脑和手机宽度，只用键盘、断网、两个标签页、开关轮着关和开。Group A 一次模型调用都没有。
- 故意改坏服务器 109 处（发现 108 处，剩下的 1 处改了也没有区别）、页面 104 处（全部发现）。
- 五份独立检查（教学、研究、后端代码、学生的角度、页面代码），每份都查出问题。最重要的三处：学生听没听建议以前记得不准，先做完 Unit 3 会让比赛模式提早打开 Unit 4，单元打开的时候切到比赛模式会留下看不见的窗口。都改了，没照做的写了原因。改完以后，页面和研究两份又看了第二遍，再找出 8 处，也改了。

**还剩什么**：
- **现在不要给学生打开**：题目、规则、页面上的话都是草稿，老师没审过。还没有一个真的学生用过。
- "Demonstrated here"、"Done"、"Checked" 都不能当成掌握的证据。Group A 和 Group B 的差别里还混着用没用定位、选了哪个单元，不能只当成教法的比较。
- 看过档案以后的第一次答对，现在还算"自己做对"。记录有了，判断的规则要到 Phase F 才接上。
- 没试过 Safari、Firefox、真的手机和读屏软件。
- 规范 4.2 的 Quick check（没把握还选 Unit 5 时先做一道检查题）没有做，它要有一道独立的检查题，留给 Phase E。
- 建议现在只用定位的答案，只到单元。推荐哪一道题是 Phase E，没有开始。TA7 还是暂停。没有提交，没有推送。

## 2026-12-25 · 作废的题不再影响定位和 Mira 的选择：改好 Codex 复查查出的两处（TA6.6 Phase B）

学生现在看到的没有变，先定位再选单元的开关还是默认不开。

"作废"是说：发现一道题有错，比如有两个正确答案，就用 `teaching_tool.py invalidate` 把那次出题作废。旧记录不改，只加一条纠错记录。

**做了什么**：
- **正在做的定位不再算作废的答案**。以前 D1 答错、后来作废了，再答错 D1a，服务器还是当成两次没答对，提早停下，说要先练基础。现在每次选下一题、停下和分组之前，都先查一遍哪些题作废了。
- **作废的题不再问，也不多给一题**。路线上有别的题可问就问别的，决定记录里写明为什么。学生原来的回答照样留着。
- **没有记忆的对照组（`agent`）读不到作废的答案了**。一次作废几道题只写一条纠错，写在其中一次运行里。这一组只读当前这次运行，以前看不到写在别处的纠错，还以为学生有困难。现在纠错写在哪次运行都算数，别的运行里学生答得怎样还是读不到。
- **同一类问题又补了几处**：从错误选项猜的误解、上一题的结果、屏幕上这道题的标签，都不再用作废的答案。还没答就作废的题，中途被打断再回来，也不会再问。
- 纠错写在哪次运行里，以前要看数据库先返回哪一行。现在固定写在最后点名的那道题所在的运行。

**为什么**：题有错，学生的答案就说明不了什么。Codex 独立复查 Phase B 时查出两处，就是上面第一条和第三条，都能重现，要求开始 Phase C 之前改好。

**改在哪里**（都在 `backend/`）：
- `app/services/teaching/` 里的 `placement_engine.py`、`placement_first.py`、`orchestrator.py`、`memory.py`、`decisions.py`、`events.py`、`assessment.py`。交给 Group B 规划器的内容变了，决定的版本从 `d5` 改成 `d6`。定位的题目和规则文件、Group A 都没有动。
- 新测试 `tests/test_teaching_withdrawn.py`。`teaching_pg_check.py` 多了一项。给 Phase C 的画面样本多了一个中途有题作废的学生。
- 说明：`docs/tutor-agent/engineering/teaching-reference-en.md`、`.claude/rules/teaching.md`。只在本机：`docs/tutor-agent/engineering/ta6.6-implementation-log.md` 的 "Codex 复查" 一节，和 `tutor-agent-runbook-zh.md`。

**怎么验证的**（全是编的学生，没有调用付费模型）：
- 两个问题都先重现，再改。纠错写在前一次运行、写在这一次运行，两种都测。规划器的部分看的是它真正收到的内容。
- 后端全量 2166 通过、1 跳过、0 失败，在没有 `.env` 的干净导出目录里跑的。真实 Postgres 上 42 项全过，新的一项是答题和作废同时发生。
- 故意改坏 66 处，测试全部能发现。
- 480 个编的学生随机答题、被打断、题目被作废，每一步都对得上。另外 185 对学生做一样的事，只有纠错写在哪次运行不同，规划器收到的内容逐字节相同。

**还剩什么**：
- TA6.5 的热身还会按作废的答案选下一题。规则写明热身保持原样，所以没有动，要不要改等你定。
- 已经结束的定位不会重算。Phase C 的报告要用标好作废的记录重新分组，不能直接读结束记录。
- 作废只管点了名的那几次出题。一道题对所有人都是错的，要写新版本的题目文件。
- 等 Codex 确认这次的修改。Phase B 的其他事和下一条一样：没有页面，12 道新题和规则都要老师看。Phase C 没有开始，TA7 还是暂停。没有提交，没有推送。

## 2026-12-24 · 先做一次很短的定位，再选单元：服务器部分做完，默认不开（TA6.6 Phase B）

学生现在看到的没有变。页面是 Phase C 的事，所以新功能有开关，默认关着。

**做了什么**：
- **学生可以先不选单元**：答几道图示题，服务器记下从哪里开始比较合适，学生再到地图上选单元。同一次运行接着变成那个单元的课。单元卡照样可以直接点，定位从来不是必须的。
- **先问 6 题，最多再加 4 题**：只有结果不清楚，或者前面都答得好，才加题。基础没过就提早停，并说明原因和从哪里开始。每次只有一条结束记录，写明是问完了、加的题用完了、缺基础、学生自己停下、中途选了单元，还是一题没答。
- **写了 12 道新图示题**：就是 Phase A 查出来缺的那 12 道。每个选项都把代码跑了一遍，只有一个对。它们算哪个技能只是提议，**每道都标着"没审过"**，答案不会变成技能证据。
- **问什么、问几题、怎么分组，都写在规则文件里**，和代码分开。老师以后定了，只改文件。学生一直用他开始时的那个版本。
- **能停、能回来、能被打断**：答案都在，回来接着做。普通练习的答案不会混进来。
- **不打分**：不给 XP、不算课程进度、不算"已验证"。Group A 和 Group B 问的题、顺序、说的话都一样，不调用模型。
- 顺手改了两处以前的问题：热身首屏打字问 "help" 会出服务器错误；导出去标识记录时，还留着评判记录和课程会话的原始编号。

**为什么**：以前第一节课一开始就要选单元，热身只有两到四题，也不影响从哪里开始。TA6.6 要先看学生会什么，再给建议。

**改在哪里**（都在 `backend/`）：
- 新文件：`app/services/teaching/placement_first.py`、`placement_engine.py`、`placement_bank.py`，题目 `app/data/teaching/placement_bank.v1.json`，规则 `placement_rules.v1.json`。
- 接进原来的流程：同一目录的 `orchestrator.py`、`memory.py`、`grading.py`、`tasks.py` 等。TA6.5 的热身 `placement.py`、技能对应关系和评分规则没有动。
- 开关：`TUTOR_AGENT_PLACEMENT=first`（默认 `on`，就是原来的热身）。
- 给 Phase C 用的画面样本：`tests/fixtures/teaching/ta66_placement_views.json`，由 `export_placement_views.py` 生成。
- 说明：`docs/tutor-agent/engineering/teaching-reference-en.md`、`CLAUDE.md`、`.claude/rules/teaching.md`。只在本机：`docs/tutor-agent/engineering/ta6.6-implementation-log.md` 的 Phase B 一节，和 `tutor-agent-runbook-zh.md`。

**怎么验证的**（全是编的学生，没有调用付费模型）：
- 规范要的八条路都走过真的服务器接口：完整、提早停、前后矛盾、不确定、跳过、看过例子、暂停后回来、被打断。
- 后端全量 2039 通过、1 跳过、0 失败，在没有 `.env` 的干净导出目录里跑的。新加 208 个测试。
- 真实 Postgres 上 41 项全过，包括几个页面同时打开、答题和选单元。
- 把每一种答法都走完，7,859 条路，没有一条卡住，也没有一条说"缺基础"却不说从哪里开始。
- 故意改坏 40 处，测试全部能发现。
- 三份独立检查，每份都查出问题。最重要的一处：给 Group B 规划器看的摘要，会受一道已经作废的答案影响。都改了，没照做的写了原因。

**还剩什么**：
- **现在不要给学生打开**：没有页面（Phase C），单元也没有全部开放（Phase D），所以建议从 Unit 2 开始时，学生还点不进去。
- 12 道新题、规则和数字都要老师看。规则文件最后列了 11 个等老师定的问题，和 Phase A 的 11 个决定有 5 个重复。
- 没有真的学生做过。这些检查只说明程序走得通，不说明题目问得好。
- 等 Codex 复查。Phase C 没有开始，TA7 还是暂停。没有提交，没有推送。

## 2026-12-24 · 清理测试数据时必须指定账号

`backend/clear_user_data.py` 移除了写在代码里的个人邮箱。每次运行都要用 `--email` 指定测试账号，漏填或只填空格会在打开数据库前退出。默认只列出记录数量，完整输入 `--apply` 才会清理。已更新 `README.md` 的预览命令和 `backend/tests/test_clear_user_data.py` 的参数与账号隔离测试。

清理脚本和教学记忆的 36 项测试在临时数据库上通过。旧提交仍保留原始文件。

## 2026-12-24 · 移除旧版难度与情绪离线报表

删除了 `backend/app/analytics/difficulty_eval.py`，并从 `README.md` 移除对应命令和目录项。这个脚本依靠旧版的情绪干预日志计算干预效果。Mira 课程不写这类日志，脚本汇总答题记录时也不区分教学组，无法用它比较 TA6.6 两组的教学效果。游戏调节难度、提供提示和记录答题的逻辑都没改。

难度控制、答题记录、课程入口、规则组教学和教学评测共 68 项测试通过。以后如需复现旧版研究，可从提交 `89bdf11` 找回脚本，使用前先替换示例中的个人邮箱。

## 2026-12-24 · 题库核查更正两处：题库里的题够，不等于学生清得掉误解；老师的表补上热身题的错误选项（TA6.6 Phase A）

Codex 复查 Phase A 时查出这两处，都说对了。这次改的是核查脚本、它的测试、报告和给老师的表。题目、评分规则、技能对应关系和学生看到的都没变。

**做了什么**：
- **误解清不清得掉，分成两件事来写**：
  - 规则是：学生选了一个指向某个误解的错误选项以后，要在另外两个地方自己答对，而且那两道题也给出了同样的错误想法，这个误解才算清掉。
  - 上一条只看了题库里的题够不够，就当成学生清得掉。其实一道题每次只抽几个错误选项，学生不一定会再遇到那一个。
  - 现在分开写。**题库里的题够不够**：24 个误解里 14 个够，7 个永远不够，和上一条一样。**学生真的清掉了没有**：用 36 个假想学生试那 14 个，选错之后全部答对，也常常清不掉。中等难度下，第一次遇到就选错的 490 次里清掉了 338 次，后来才选错的 1,827 次里清掉了 643 次。
- **老师的表补上了热身题的错误选项**：七道热身题里有六道，表里没写错误选项。现在列的是学生页面上真正显示的选项。"Not sure" 单独一列，不算错。8 道演示题也有类似的错，一起改了。
- **老师的表重新做了一份**：做之前确认过，旧表里没有老师填的内容。以后只要有人改过这张表，脚本就不会再覆盖它。
- **改的时候又查出一处我自己的错**：报告说规范 6.2 的演示例子，后面的课能清掉那个误解。其实清不掉，已经改正。

**为什么**：老师要照这张表做决定，后面做"下一题"也要照这份报告。如果把"题库里有"当成"学生遇到过"，就会漏掉该挑的题。

**改在哪里**：
- `backend/teaching_bank_audit.py`，测试 `backend/tests/test_teaching_bank_audit.py`（28 个变成 44 个）。
- 报告 `docs/tutor-agent/TA6.6-bank-audit.md`；说明 `docs/tutor-agent/engineering/teaching-reference-en.md`、`.claude/rules/teaching.md`（结果跟抽题有关的测试，要先定好抽到什么）。
- 只在本机：表 `docs/tutor-agent/evaluation/ta6.6-bank-review.xlsx` 和同名的 `.json`，过程记录 `docs/tutor-agent/engineering/ta6.6-implementation-log.md`。

**怎么验证的**（没有调用付费模型）：
- Codex 指出的那个测试，结果要看抽到什么：单独重复跑 30 轮，有 9 轮失败。所以上一条写的"1809 通过"有运气的成分。现在抽到什么由测试定好，"又给出了那个选项"和"没有给出"各有一个测试，都在服务器上走完整个过程。
- 故意改坏 12 处，例如放松评分规则、把 "Not sure" 当成错、覆盖老师改过的表。测试全部能发现。
- 后端全量 1825 通过、1 跳过，在没有 `.env` 的干净导出目录里跑的。又跑了 6 遍全量，每次抽的题都不同，没有一次失败。核查和热身的测试另外重复了 28 轮，也没有失败。

**还剩什么**：
- 还是等老师看表。旧表如果已经发出去了，决定 1 到 10 没有变，只有决定 11 的说明变了。
- 服务器的第一个毛病比上一条写的范围大：学生把有那个错误选项的题都做过以后，服务器还是说"差一次答对"。先记下，没有改，Phase E 和 Phase F 要处理。
- Phase B 没有开始，TA7 还是暂停。

---

## 2026-12-24 · 题库核查：每一步到底问什么、算在哪个技能上、还缺什么（TA6.6 Phase A）

**做了什么**（只核查。题目、技能对应关系、评分规则和学生看到的都没变）：
- 五个单元、十二个操作，一步一步查完，共 190 步：课里 166 步，热身 7 步，只在老师演示里的 17 步。每一步写清楚它真正问什么、现在算在哪个技能上、错误选项对应哪个误解、得到帮助之后还有没有题能证明学生自己会。
- **题目能用**：每个选项都运行过，对的能得到正确结果，错的得不到。服务器把 1,537 个答案各判一遍，没有一个判错。题目好不好，要老师来看。
- **但现在还不能直接用来做推荐**，有六个原因：
  - **有的答案算给了它可能没有体现的技能。** 每道题读了两遍，两遍都是 AI 帮忙读的，不是老师。166 步里，两遍都这么认为的有 49 步，只有一遍的有 21 步。例如 `deleteEntireList` 的循环有四个空，都算"先保存再覆盖"，其实只有一个空问的是这个。
  - **得到帮助之后，常常没有下一题。** 学生第一次进单元时，62 个空里至少有 39 个，没有第二题能证明他自己会了。
  - **有的误解永远清不掉。** 24 个误解里有 7 个是这样：学生选错一次，后面就算全部答对，那个技能也不能算"已验证"。还有 2 个要看是在哪里选错的。
  - **Unit 1 要用的基础技能还没有证据。** "看懂箭头"和"移动指针"，课里没有一个答案算给它们。"变量和箭头的区别"到 Unit 2 才算。
  - **规范要的 12 道新图示题，一道都还没有。**
  - **大部分内容验证不了。** 题量只够验证 12 个技能里的 7 个、12 个操作里的 2 个。一直答对的学生最多 6 个技能。
- 没有老师审过的对应关系，每一行都标了"没审过"。我没有替老师签。
- 给老师做了一张表，先看里面的 11 个决定，大约 25 分钟。

**为什么**：TA6.6 要让 Mira 推荐下一题，并说出学生会什么。题目算错了技能，推荐和结论都会跟着错。

**改在哪里**：
- 报告 `docs/tutor-agent/TA6.6-bank-audit.md`（英文，进 Git）。给老师的表 `docs/tutor-agent/evaluation/ta6.6-bank-review.xlsx` 和过程记录 `docs/tutor-agent/engineering/ta6.6-implementation-log.md` 只在本机。
- 核查脚本 `backend/teaching_bank_audit.py`（免费，只读）。每一步问什么写在 `backend/app/data/teaching/bank_notes.v1.json`（草稿，应用不读它）。
- 测试 `backend/tests/test_teaching_bank_audit.py`（28 个）、`test_teaching_warm_up_replay.py`（20 个）和样例 `fixtures/teaching/ta65_warm_up.json`。
- 说明 `README.md`、`CLAUDE.md`、`.claude/rules/question-bank.md`、`docs/tutor-agent/engineering/teaching-reference-en.md`。

**怎么验证的**（没有调用付费模型）：
- 两个独立的检查，都是 AI 做的，只读：
  - 一个没看过我的结论，把 130 道题重新读了一遍，100 道结论一样。对比之后发现，我有 18 处没按自己定的标准读。改掉之后是 114 道一样。
  - 另一个拿报告第一版对照代码，找出 12 处要改。例如第一版写"只有两个误解清不掉"，是错的。我逐条运行代码确认，都改了。
- 热身对新学生没变：TA6.5 的代码和今天的代码，对每个选项、33 条路线、11 节课给出一样的结果。
- 排序题的 29,900 种排法都运行过，能用的没有一种判错。
- 报告里的数字由测试对账，以后题库变了，测试会提醒。
- 后端全量 1809 通过、1 跳过，在没有 `.env` 的干净导出目录里跑的。

**还剩什么**：
- **等老师看表。** 规范要的是一份老师审过的对照表，这一条还没完成。决定 1 到 5 和 10 会改变算分的技能，定了以后"能验证什么"要重新数。
- **查出服务器有两个毛病，先记下，没有改：**
  - 上面说的 9 个误解里有 7 个，服务器不知道已经没有题了，会一直说"还差一次答对"。
  - 简单那一档最多问两个空，别的行填好了给学生看。服务器只记问过的空。所以下一题问到刚看过的那一行，答对了也算"自己会"。
- **AI 题库不用为 TA6.6 补。** 有 Mira 的课不会把它的题给学生，里面也没有图示题。要知道的是：在 Competitive 模式里，一种题只剩 3 道或更少时，应用自己会在后台调用付费模型补题。现在 72 种里有 24 种是这样。
- Phase B 没有开始，TA7 还是暂停。

---

## 2026-12-24 · 第一节课的热身只认自己问到的答案

**做了什么**：
- 学生第一节课开头有 2 到 4 道图示热身题，用来看从哪里开始。普通练习也会出同样的诊断题。以前，学生早先在练习里答过的题，热身会当成自己问到的：
  - 练习里 D1 答对，热身就跳过 D1，直接问 D2。
  - 练习里 D1 答错，热身就直接问它的复查题 D1a。
  - 练习里 D1 到 D4 都答过，热身一道不问就结束。
- 现在只恢复带热身标记、而且版本相同的答案。普通练习的答案不管对、错还是"不确定"，都不算。热身会自己再问一遍，并记下这道题以前见过。
- 中途离开的热身照样接着做，只接自己问到的那几题，中间去做过练习也不影响。
- 换了版本，新热身不会用旧版本的答案。换版本时正开着的热身，仍按它开始时的版本记录。
- 老师页面有同一个错：普通诊断题的答案也写成 "in the warm-up"。一起改了。

**为什么**：热身的结果要用来判断学生从哪里开始，混进别处的答案，结论就不可靠。TA6.6 的定位测试也要建在这上面。问题是 Codex 复查时发现的。

**改在哪里**：
- `backend/app/services/teaching/`：`placement.py`（`due`，版本 `place1` 改成 `place2`）、`orchestrator.py`（标记用这次热身自己的版本）、`teacher.py`（老师页面的措辞）、`policies.py`（版本 `ta6.5-2026-12-24.7`）。题目、出题顺序和 Mira 的话都没变。
- 测试 `backend/tests/test_teaching_placement.py`（新加 10 个，共 22 个）、`test_teaching_record.py`（老师页面的措辞）；说明 `docs/tutor-agent/engineering/teaching-reference-en.md`。

**怎么验证的**（没有调用模型）：
- 10 个新测试在旧代码上全部失败，改完全部通过。
- 后端全量 1761 通过、1 跳过，在没有 `.env` 的干净导出目录里跑的。
- 重新导出学生页面的样例，和原来一样。

**还剩什么**：
- 改之前的热身记录（`place1`）可能混有普通练习的答案，以后分析时要和 `place2` 分开看。本机数据库里现在一条热身记录都没有。

---

## 2026-12-24 · 误解检查脚本也要先批准；批准的次数现在是硬上限，自动重试也算在里面

**做了什么**（只改手动跑的付费脚本，学生看到的没变）：
- **`misconception_llm_check.py`（让 AI 猜误解的离线检查）也先停下来等批准**：不写次数，它只说要调用 130 次，然后停下。`--dry-run` 照常免费。
- **查了 SDK 的自动重试，确实会超出批准的次数**：
  - 网络不好或者对方过载时，SDK 会自己把同一次调用再发一两遍。用假网络实测，这个脚本数出来是 130 次，最坏会发 390 个请求。
  - 另外两个脚本还有自己的漏洞：旧 tutor 的接口失败后会把整轮再试一次（`opener_matrix.py` 走这里）；`tutor_sim.py --auto-student` 自己建了一个客户端，不受我们设置的管。
- **现在批准几次，最多就发几个请求**：在发请求的地方数，重试也算一次，用完就停。所有付费脚本都一样，包括 `teaching_eval.py`。
- **没有得到回答的题不再算成"答错"**：重试会用掉名额，最后几题可能没有回答。误解检查的报告把它们单独列出来，不算进一致率。

**为什么**：批准的数字要靠得住。以前它只是正常情况下的次数，网络不好时会多花钱。

**改在哪里**：
- `backend/app/services/anthropic_client.py`（`approved` 和 `_Client`）、`backend/misconception_llm_check.py`、`backend/tutor_sim.py`、`backend/opener_matrix.py`、`backend/teaching_eval.py`。
- 测试 `backend/tests/test_paid_scripts.py`（新加 5 个，共 11 个）；说明 `README.md`、`.claude/rules/backend.md`。

**怎么验证的**（没有调用真模型，全部用假网络）：
- 同一个一直过载的假网络：改之前发 390 个请求，改之后批准 130 次就正好发 130 个，没批准是 0 个。
- 后端全量 1751 通过、1 跳过，在没有 `.env`（没有密钥）的干净导出目录里跑的。

**还剩什么**：
- 本机题目池先不补，等 TA6.6 Phase A 查完题库再决定。
- 会花钱的脚本现在都有这个检查。网页上管理员用的 `POST /api/gm/test-generation` 也会调用模型，它不是脚本，没有批准这一步，只限制每次最多 60 次调用，自动重试不算在里面。

---

## 2026-12-24 · 补题脚本先报数、等批准；数题时不算过期的题，清理时不删好题

**做了什么**（只改手动补题的脚本 `refill_pool.py`，学生看到的没变）：
- **先报数，等批准**：
  - 不写批准的次数，它只说要补几道、有几道过期、最多调用多少次模型，然后停下，不调用模型也不删题。
  - 写上同一个数字（`--approve-calls 数字`）才开始。按误解补题（`--misconceptions`）也一样。
  - 不花钱的 `--tag-existing` 和 `--rehash` 照常直接跑。
- **数题时只算还能用的题**：每道题里存着生成时的代码。代码模板改了以后，旧题就过期，不会再发给学生。脚本以前把过期的题也算进去，显示 "full"，所以该补的没有补。
- **清理时只删过期的题**：`--purge` 以前先把范围里的题全部删掉再生成，不写操作名就是 12 个操作全删。如果这时余额不足或断网，好题也没了。现在好题一直留着。
- **批准检查只剩一份代码**：原来三个脚本里各有一份，现在四个脚本共用 `anthropic_client.approved`。

**为什么**：这是上一条里剩下的一项。这个脚本跑错一次，丢的不只是钱，还有题。

**改在哪里**：
- `backend/refill_pool.py`；`backend/app/services/question_pool.py`（一道缺的题最多生成几次，写成两个常量，脚本按它们算次数）；`backend/app/services/anthropic_client.py`。
- 改用共用的检查：`backend/tutor_sim.py`、`backend/opener_matrix.py`、`.claude/skills/gen-check/gen_check.py`。
- 测试 `backend/tests/test_paid_scripts.py`（新加 3 个，共 6 个）；说明 `README.md`、`.claude/rules/question-bank.md`。

**怎么验证的**（没有调用真模型）：
- 后端全量 1746 通过、1 跳过。
- 测试里让假模型一直给不能用的回答：实际调用的次数正好等于要批准的数字，跑完以后好题一道没少。
- 在本机真实的题目池上试了五种没批准的跑法，都停住了，题数前后都是 363。

**还剩什么**：
- 本机池里的 363 道题有 115 道已经过期：insertAtTail 30 道、insertIntoEmpty 29 道、mergeSortedLists 26 道、detectCycle 30 道。补满要 112 道，最多调用 672 次，估计不到 1 美元。还没有跑，要先批准。
- `misconception_llm_check.py`（让 AI 猜误解的离线检查）也会花钱，一次大约 130 次调用，还没有这样的检查。

---

## 2026-12-24 · 开发文档查漏补缺，旧 tutor 的检查脚本搬回来，TA 规范进 Git，积压的改动分批提交

**做了什么**：
- **旧 tutor 的两个检查脚本搬回来了**，现在放在 `backend/`：
  - `tutor_sim.py`：用编好的学生情景直接问旧 tutor，检查有没有漏答案、空回复。
  - `opener_matrix.py`：把旧 tutor 在 36 道题上的开场白和提示列成 Excel，可以和上一次对比。
  - Quinn 用的 `npc_sim.py` 没有搬，最后一版在提交 `9174e08` 里。
- **会花钱的脚本先停下来等批准**：这两个脚本和 `gen_check.py` 会先说最多要调用多少次模型，命令里写上同一个数字（`--approve-calls 数字`）才开始跑。`tutor_sim.py --show-context` 不花钱，可以直接跑。
- **研究规则补全**：
  - 改前后测、误解记录、入口实验室的代码时，Claude 也会自动读到研究规则。
  - 规则里写进了课堂实验要一起设好的 8 个开关。
- **"A" 和 "B" 不再单独写**：对照的两组写 Group A、Group B，开发步骤写 Phase A 到 Phase H。原来单独一个 "A" 两种意思都有。
- **小错**：
  - `CLAUDE.md` 里 `config.py` 的路径。
  - 代码注释里 14 处文档路径。文档搬到 `docs/tutor-agent/` 以后，它们没跟着改。
  - README 的项目结构补上 Mira 的代码，去掉过期的测试数量。
  - `config.py` 对 `TUTOR_AGENT_MODE=shadow` 的说明写反了。原来写学生看不到新东西，其实课会对学生打开，由规则来教，模型的提议只记录、不显示。
- **TA 规范进 Git**：`docs/tutor-agent/` 里的 `TA6.5.md`、`TA6.6.md` 和 `engineering/teaching-reference-en.md`。`docs/` 里别的文件还是只在本机。
- **删掉 5 月留下的旧工作区** `.claude/worktrees/wizardly-bhaskara-6edc97`。里面的代码 Git 里都有。
- **积压的改动分 8 批提交到本地 `main`**：12 月 21 日以来的 Tutor Agent（TA0 到 TA6.5），加上这次的文档。没有推送。

**为什么**：
- 新的 `CLAUDE.md` 清楚多了，但精简时也去掉了还在用的东西。Competitive 模式、课堂实验、Tutor Agent 关掉的时候，学生用的还是旧 tutor，改它的前后都要对比回复。
- 规范原来只在本机。换一台电脑或者换人接手，就读不到 `CLAUDE.md` 指的文件。

**改在哪里**：
- 文档：`CLAUDE.md`、`README.md`、`.gitignore`、`.claude/rules/`（`backend.md`、`teaching.md`、`research-integrity.md`）、`.claude/skills/`（`ta-phase`、`gen-check`）。
- 脚本：`backend/tutor_sim.py`、`backend/opener_matrix.py`、`.claude/skills/gen-check/gen_check.py`；测试 `backend/tests/test_paid_scripts.py`（3 个）。
- 只改注释：13 个后端文件里的文档路径，`backend/app/config.py` 的 shadow 说明，`frontend/src/services/tutorOpener.js` 开头的说明。

**怎么验证的**（没有调用真模型）：
- 把要提交的内容单独导出到空文件夹里跑，确认不靠本机没提交的文件：后端 1743 通过、1 跳过，前端 350 通过，两种构建都成功。第 1、2、3、5 批也各自单独导出跑过，都通过。
- 7 个数据库迁移和同时操作的检查，在一次性的 Postgres 数据库上 37 项全过（`teaching_pg_check.py`）。
- 三个花钱的脚本：不写次数、写错次数都不跑。`opener_matrix.py` 用假模型从头到尾跑通了 insertAtHead 的三种题型。
- 要提交的文件都查过，没有密钥和学生数据。

**还剩什么**：
- 还没有推送到 GitHub。
- 这三份规范里链接的实施记录、运行手册等文件还是只在本机，在 GitHub 上点开会找不到。
- `refill_pool.py`（往题目池里补题）也会花钱，还没有这样的拦截。
- 真模型还是没有调过。第一批仍然是成对评估的 16 次调用，要先批准。

---

## 2026-12-23 · 精简 Claude Code 项目入口和开发分工

- `CLAUDE.md` 从 588 行缩到 37 行。`.claude/agents/` 定义七个按需调用的角色，只有前后端工程师有修改工具。`.claude/rules/` 的五份规则按文件路径加载。`.gitignore` 允许跟踪角色和规则文档，本地设置及工作区仍被忽略。
- 保留并缩短 `/dev` 和 `/gen-check`，新增 `/ta-phase` 及 `/teaching-evaluation`。删除旧对话模拟、旧自适应评估和新增操作三个 Skill，移除旧聊天、开场回复与 Quinn 的三个专用模拟脚本。题库检查要点已并入 `question-bank.md`。更新根目录 README 和两处过期的源码说明，游戏逻辑未改。
- TA 阶段实现细节移至本机 `docs/tutor-agent/engineering/teaching-reference-en.md`，同步 `docs/tutor-agent/README.md`。后续按指定阶段接手，无需每次读取旧版设计。
- 核对了角色权限、命令说明、文档链接与十个路径样例。离线跑通 12 组成对回放，相关后端测试 424 个通过，前端 110 个通过。测试有依赖及时间接口弃用警告。没有运行真实 Claude 会话、付费模型或 TA6.6 开发。

---

## 2026-12-23 · Tutor Agent TA6.5：E 期做完：老师读得懂每个决定、费用、演示里换决策者、负载测试跑课、成对评估的材料（真模型批次等批准）

**做了什么**（只给老师和研究用；学生看到的、规则决定的、模型看到的都没变）：
- **一个决定的五问记录**：老师在管理页点开一个决定，就能读到五件事。
  - 发生了什么：哪道题、哪一步、第几次、学生选了什么、服务器怎么判的、之前给过什么帮助。
  - 为什么这样做：分配的策略、谁决定的、可选的动作、几个猜测、引用的证据（还原成记录里的一句话）、理由。
  - Mira 实际做了什么：提议的、页面拿到的、学生看到没有、帮助接受没有、检查通过还是被拒、有没有兜底。三样分开说。
  - 有没有用：学生的下一个动作（打字提问也算，原文不存）、下一个答案算哪一类、过了多久、之后又要了几次帮助；还不知道的写"未知"，不猜。
  - 能不能审计：版本、时间、调用次数、token、估计费用和价格来源、失败原因；真模型、假模型、演示替身、兜底、shadow 分开标。
- **决定行多记两样**（新迁移 `c3f1a9d27e44`）：哪个客户端回答了这次调用，页面为它拿到了什么。
- **费用**：
  - 价格表放在 `anthropic_client.PRICES`，2026-12-23 从官方价格页查的。Haiku 5.5：输入 $0.10、输出 $0.50 / 百万 token；提示超过 10 万 token 时更贵。表里写着价格页地址和查价日期。
  - `python teaching_tool.py cost` 按策略、执行方式、来源分组；只有真调用算计费，假模型只说"同样的 token 要多少钱"。
- **老师演示里换决策者**：
  - 原来的动作轨迹单独存着。换一个决策者重放时，屏幕不是同一个板就停下，说明第一个对不上的动作和原因，给一个同样对错的动作接着走。
  - 换回原来的决策者，全部动作恢复。旧答案不会被硬塞到新的板上。
  - 脚本学生的答案也这样处理。
- **负载测试改成跑课**：学生点单元卡开课、先热身、再做游戏的题。A 组和 B 组都跑；新加的检查有：学生之间不串、每道结束的课题只写一次游戏记录、每次模型调用都对上一个决定、A 组不调模型。
- **成对教学评估**（`backend/teaching_eval.py`）：
  - 12 个合成学生的时刻，A 组和 B 组在同一个板、同一个错答、同样的历史上各回答一次。
  - 出 5 个文件：给作者看的表、机器读的 JSON、给两位老师的**盲评表**（顺序打乱、看不出哪组；十项打分，可以弃权、写评论，两人的分歧自动比较）、单独的答案键（Excel 和 JSON 各一份）。
  - 每个文件都写着"合成的，不能推断真的学习效果"。
  - 已用替身生成一份（不调模型）。真模型那一份要 16 次调用，没有批准就拒绝运行。
- **浏览器走查找到 10 个问题，都改了**：
  - 记录漏了打字提问；"不是新的题"被说成"不是第一次尝试"；课题的决定显示了学生看不到的一句"为什么"；提议的标题和正文连在一起；热身的 "Not sure" 被说成预测（D 期留下的）。
  - 手机宽度下管理页被挤出屏幕、下拉框溢出。
  - 演示第一次打开时报"请求被取消"；脚本学生换决策者时没有说明也没有能接上的动作；"接着走"以后原来的轨迹和"回去"按钮不见了。

**为什么**：TA6.5 规范的 E 期和第 9 节。老师要能检查 Mira 每次给了什么、学生接着做了什么；费用要有来源；演示里比较两种策略时不能把旧答案塞到新的板上；交接要有成对评估、两人评分表和分开说的发布评估。

**改在哪里**：
- 后端新文件：
  - `app/services/teaching/cost.py`、`teaching_eval.py`；
  - 迁移 `alembic/versions/c3f1a9d27e44_tutor_agent_decision_record.py`；
  - 测试 `test_teaching_record.py`（21 个）、`test_teaching_eval.py`（7 个）。
- 后端改了：
  - `anthropic_client.py`（价格表）、`app/models/teaching.py`（两列）；
  - `teaching/teacher.py`（五问记录、措辞）、`decisions.py`（来源）、`planner.py`（记下客户端和缓存 token）、`orchestrator.py`（存页面拿到的）、`sandbox.py`、`contracts.py`（答案绑板、分叉）、`lesson_teacher.py`（替身不再说修错的修法"没问题"）；
  - `teaching_tool.py`（`cost`）、`teaching_pg_check.py`（37 项）、`teaching_load_test.py`（`--mode lesson`、`--placement`）；
  - 测试 `test_teaching_sandbox.py`、`test_teaching_admin.py`。
- 前端：`TeacherDetail.jsx`、`AgentDecisions.jsx`、`AgentStudio.jsx`、`studio.js`、`presentation.js`、`AdminDashboard.jsx`、`lessonViews.fixtures.json`（重新导出）；测试 `studio.test.js`、`presentation.test.js`。
- 文档：
  - `CLAUDE.md`；
  - 本地的 `docs/tutor-agent/engineering/ta6.5-implementation-log.md`（E 期全部记录、测试矩阵、截图对照、出口检查、发布评估）、`ta6.5-architecture-zh.md`（14.1、16 节）、`tutor-agent-runbook-zh.md`（先迁移、负载测试跑课、费用）；
  - 截图在 `docs/tutor-agent/screenshots/ta6.5-e/`（22 张）。B 期的 69 张原来只在临时文件夹里，复制到 `ta6.5-b/`。
  - 评估材料在 `docs/tutor-agent/evaluation/ta6.5-e/stand-in/`。

**怎么验证的**（全是合成账号和一次性数据库，模型用假模型或替身）：
- 后端全量 1740 通过、1 跳过；教学测试 563；前端 350；改过的前端文件 lint 0 个问题；两种构建都成功；一次性 Postgres 上 `teaching_pg_check.py` 37/37。
- 负载测试 30 个学生，三次全部通过，错误 0：
  - B 组课堂节奏：判题 p95 0.07 秒，等 Mira p95 1.67 秒，258 次假模型调用。
  - A 组：模型调用 0。
  - B 组压力节奏：判题 p95 0.11 秒。
  - 延迟都是模拟的。
- 浏览器走查（电脑、390 px）：B 组一道填空题从头到尾、找 bug、老师的五问记录、被拒绝兜底的决定、演示里换决策者再换回来。
- 没有调用真模型。

**还剩什么**：
- **真模型从没调过**。第一步是成对评估的真模型批次：16 次 Claude Haiku 5.5 调用，只用合成学生，估计约 $0.01，要用户批准。然后两位老师盲评。
- 发布评估（实施记录 E 期）：离线工程就绪；真模型验证没做；研究没就绪（老师审内容、架构文档第 17 节的研究决定、伦理审批、TA7 的分组和导出）。
- B 组的 Mira 在课题上问问题、给小例子的画面没有截图：替身不会这两样。
- 替身的话很单薄，演示里的 B 组不代表真模型。
- B 组不超过学生挣到的题型上限。
- 8013 的老师演示还是旧代码，要重开 `npm run demo:tutor`。部署前要 `alembic upgrade head`。
- 还没有 commit。TA7 继续暂停。

---

## 2026-12-23 · Tutor Agent TA6.5（进行中）：D 期做完：第一节课的热身、回来的学生、进度、删旧代码

**做了什么**（只在 `TUTOR_AGENT_MODE` 开着时起作用；关着时一切照旧）：
- **第一节课先热身**：第一道课题之前，Mira 先说为什么做几个小题，然后是 2-4 个小图题（实验室的 D1-D4 和复查题，用实验室自己的规则选）。
  - 两组一模一样，每一步都是代码决定，不调模型。
  - 屏幕上不给对错；可以选 "Not sure"；第一个画面可以先看一个例子（算帮助，照实记）；随时可以跳过，已有的答案留着。
  - 答案记成预测，不算掌握的样本；不算课题，不写游戏的记录。每个学生只做一次；中途离开，下次接着做。
  - 开关 `TUTOR_AGENT_PLACEMENT`（默认开）。
- **回来的学生**：
  - 没做完：路径上说上次停在哪里，"继续"回到同一个画面。
  - 上一课做完了：只有记忆组（`agent_memory`）在欢迎前听到 "Last lesson: 20 questions, 20 of them right on your own on the first try."，两个数都从记录数。A 组、无记忆组、shadow、模型关着时只有单元的欢迎。
- **进度**：
  - 一个技能只显示现在的结论（被取代的"已验证"不再出现）。
  - 同一句表扬刷新后不再弹出。
  - 课的小结下面加了 "Your skills across practice sessions"，题库不够的地方照实说。
  - 走查时发现的：日期用的是 UTC，美国晚上会显示第二天的日期 → 页面把时区发给服务器，日期按学生自己的日子写；同一个操作的三种题只写操作名，看不出"不同种类" → 每条带上题型；手机上日期在中间断行 → 不断行。
- **路径上的推荐卡**：和单元卡开的是同一节课。换账号时页面直接回到首页，不会出现上一个学生的课。
- **删掉的旧代码**：AgenticSession 里的 Mira 分支（AgenticSession 只剩比赛模式和开关关着时用）、`TeachingEntry`、`miraGame.js`（和它的 23 个测试）、`useMiraConversation`。
- **回退演练**：课中间关掉入口，路径回到旧游戏；再打开，"继续"回到同一道课题。模型开关也一样。

**为什么**：TA6.5 规范的 D 期：把进门、诊断、继续、显示、小结和提醒合成一条路，去掉被取代的界面；第一次来、做完再来、中途再来、换账号、帮助按规则放出、键盘、手机、回退都要验证。

**改在哪里**：
- 后端新文件：`teaching/placement.py`；测试 `test_teaching_placement.py`（12 个）、`test_teaching_return.py`（10 个）、`test_teaching_rollback.py`（2 个）。
- 后端改了：`orchestrator.py`、`turns.py`、`contracts.py`（`placement_ended`）、`runtime.py`、`sandbox.py`、`teacher.py`、`policies.py`（`ta6.5-2026-12-23.6`）、`assessment.py`（进度页的日期和题型）、`routes/teaching.py`（`/me/progress?tz=`）、`config.py`、`teaching_tool.py`、`teaching_pg_check.py`、`export_lesson_views.py`、`tests/conftest.py`；测试 `test_teaching_assessment.py`、`test_teaching_admin.py`、`test_lesson_view_fixtures.py`、`test_teaching_policy.py`。
- 前端：新 `LessonEntry.jsx`；改 `LessonSession.jsx`（热身卡、例子卡、小结上的技能）、`lesson.js`、`GameMira.jsx`、`SkillReview.jsx`、`presentation.js`、`TeachingBoard.jsx`、`teaching.css`、`services/teachingApi.js`、`UnitPath.jsx`、`App.jsx`、`AgenticSession.jsx`（回到 HEAD）、`FillBlankBoard.jsx`、`FindBugBoard.jsx`、`lessonViews.fixtures.json`（加了热身的 7 个画面）；测试 `lesson.test.js`、`presentation.test.js`。删掉 `TeachingEntry.jsx`、`miraGame.js`、`miraGame.test.js`、`useMiraConversation.js`。
- 文档：`CLAUDE.md`；本地的 `docs/tutor-agent/engineering/ta6.5-implementation-log.md`（D 期的全部记录、走查表、出口检查）、`ta6.5-architecture-zh.md`（12、13 节：D 期实际做法）、`tutor-agent-runbook-zh.md`（热身开关、课中间怎么关和开）；截图在 `docs/tutor-agent/screenshots/ta6.5-d/`。

**怎么验证的**（全是合成账号和一次性数据库，模型用替身）：
- 浏览器走查（电脑、390 px、只用键盘）：第一次来的热身全程、例子、"Not sure"、中途离开再继续、跳过、A 组和 B 组做完再来、换账号、B 组答错后等待和兜底、回退、小结上的技能。找到 7 个问题，都改了（实施记录里有表）。
- 后端全量 1708 通过、1 跳过；教学测试 531；前端 346；改过的前端文件 lint 0 个问题；两种构建都成功；一次性 Postgres 上 `teaching_pg_check.py` 35/35。
- 没有调用真模型。

**还剩什么**：
- E 期：老师视图和回放、沙盒里的策略比较、费用报告、负载测试改成课、成对评估材料、两个审阅者的表、发布评估、规范 10.2 的截图。
- 没改的小问题（实施记录里列着）：老师视图把热身的 "Not sure" 说成预测；继续时动画会再开一次；实验室题的代码用 `p`；热身后第一题 Mira 还说 "Hi, I'm Mira"（A 组基线的话）。
- 真模型批次要先报调用次数和费用，等用户同意。8013 的老师演示还是 12-21 的代码，要重开 `npm run demo:tutor`。
- 还没有 commit。

---

## 2026-12-23 · Tutor Agent TA6.5（进行中）：C 期做完：B 组的 Mira 在课程题上自己决定怎么教

**做了什么**（只在 `TUTOR_AGENT_MODE` 开着、学生分在 B 组时起作用；A 组和入口关着时一切照旧）：
- **B 组的 Mira 自己决定怎么帮**：学生在课程题上答错、点 "Show me a hint"、打字提问时，服务器把事实交给模型：
  - 这道题、板上的链表、学生选了什么、服务器判的对错；
  - 这个答案在板上运行出什么结果（学生没看到这个运行）；一个 3 个节点的小例子；
  - 这道题上 Mira 说过什么、用的什么办法、学生看了哪些帮助；
  - 学生以前的记录（`agent_memory` 组才有）。
  - 答案本身从不交给模型。学生打的字只在调用时交给模型，不存。
- 模型选一个动作（解释、问一个问题、换个小例子、放动画、给这一步的提示、问要不要帮助、或者安静地让学生再试），写出 Mira 的话。
- **每句话显示前都由代码检查**：太长；提前给答案（按题型：空里的词、bug 行的行号或位置、修法、正确的顺序）；编出来的数字或名字；说"你掌握了"或给学生贴标签；学生卡着时只问空的问题；重复刚说过的话；同一步上刚失败的同一种办法。不过关就用 A 组在同一时刻的动作。
- **打字提问**：Mira 在她自己的一轮里回答，上面写着学生问的话。
- **等待**：模型最多 8 秒、不重试。页面上 Mira 显示她在想什么，学生可以继续做；超时或学生先动了，就用规则。
- **最后提示两组都由代码管**，B 组不能提前给，也不能不给。学生说了 "I'll keep going" 以后，这一步不再调用模型。
- **shadow 和模型开关**：shadow 时学生看到的是 A 组的，模型的建议只记下；模型关掉时 B 组用 A 组的动作，并记下原因。A 组 0 次模型调用。
- **老师看得到**：每个决定写着模型怎么看这个学生、用的什么办法、被拒的原因。老师抽查表加上了 B 组的固定话和按钮。老师演示能演 B 组的课程题。

**为什么**：TA6.5 规范的 C 期：恢复"先诊断、再计划、再解释"的教法。B 组用学生实际的错、掌握的证据和以前的帮助，决定什么时候问、解释、演示或等待；同时保证不泄露答案、不编造、能回放。

**改在哪里**：
- 后端新文件：`teaching/lesson_teacher.py`（模型看到什么、合同 v2）、`teaching/delivery.py`（话的检查）。
- 后端改了：`orchestrator.py`、`actions.py`、`guards.py`、`planner.py`（`pl2`）、`decisions.py`（`d5`）、`turns.py`、`sandbox.py`、`teacher.py`、`policies.py`（`ta6.5-2026-12-23.4`）、`anthropic_client.py`（新的 `lesson` 客户端：8 秒、不重试）；工具 `teaching_tool.py`（抽查表）、`export_lesson_views.py`（B 组画面样本）、`teaching_pg_check.py`（新的并发检查）。
- 前端：`runState.js`、`useTeachingRun.js`、`lesson.js`、`LessonSession.jsx`、`GameMira.jsx`、`AgentDecisions.jsx`、`TeacherDetail.jsx`。
- 测试：新的 `test_teaching_lesson_b.py`（52 个）；`test_model_contract.py`、`test_lesson_view_fixtures.py`、`test_teaching_admin.py`、`lesson.test.js` 加了检查。
- 文档：`CLAUDE.md`；本地的 `docs/tutor-agent/engineering/ta6.5-implementation-log.md`（C 期的全部记录和出口检查）、`ta6.5-architecture-zh.md`（9.7 节：和设计不一样的地方）。

**怎么验证的**（都用替身模型）：
- 规范 6.4 的例子（找 bug，学生点了第 1 行）：四种学生（初学者、跟踪循环有困难、有经验的笔误、以前在类似的题上失败过）各带自己的记录，四种不同的动作都过了检查、上了屏幕。
- 问了没帮上、解释了没帮上：同一种办法再来会被拒，换一种才过。三种题型、五种错法（填空选错、修错、放错一步、用了干扰行、另一种也对的顺序）都测了；每一种泄露的话都被拦下。
- 测试找到一个真问题：最后提示开了以后，Mira 说出选项里的值会被当成"编造"拒绝。改成板上的选项也算有依据。
- 后端全量 1679 通过、1 跳过；教学测试 502；前端 357；改过的前端文件 lint 0 个问题；两种构建都成功；一次性 Postgres 上 `teaching_pg_check.py` 35/35（新加的一项：模型的回答和学生的下一步同时到，只落一个）。
- 没有调用真模型。

**还剩什么**：
- 真模型还没调过：替身只证明管线对，不证明教得好。真模型批量跑之前先报调用次数和费用，等用户同意。
- 白话里的泄露（例如"先建节点"）代码抓不到，靠提示词和老师评估（E 期）。
- 这次老师演示的构建写进了 `frontend/dist-tutor-demo`（B 期是写到临时目录）。8013 的演示服务器是 12-21 启动的旧代码，要重开一次 `npm run demo:tutor`，页面和后端才一致。
- D 期（删旧代码、第一次诊断、回访、进度事件）、E 期（老师视图、负载测试改成课、评估材料）。
- 还没有 commit。

---

## 2026-12-23 · Tutor Agent TA6.5（进行中）：B 期做完：入口保护、课的页面、浏览器走查、出口检查

**做了什么**（只在 `TUTOR_AGENT_MODE` 开着时起作用；关着时一切照旧）：
- **B5 入口保护**：Tutor Agent 开着时（shadow 也算），单链表的 Stress-Free 练习就是和 Mira 上的课。旧游戏的开局和记分、旧 tutor、聊天推情绪、`/api/progress` 建会话，在这里都返回 409，不调模型、不存东西。课自己的会话只归教学接口。比赛模式和别的模块不变。
- **B6 课的页面**：
  - 学习路径上点单元卡就开一节课：欢迎（Mira 说这个单元的要点）→ 20 道题 → 小结 → 回路径。路径上不再有单独的 "Practise with Mira" 卡。
  - 题板用的是游戏自己的三种板（填空、找 bug、排序），画的是服务器给的数据，对错只听服务器的。
  - Mira 和游戏里是同一个角色，可以打字问；按钮就是这一屏能做的动作；不在屏幕里时顶栏有未读点。
  - 动画、最后提示、解锁的两个按钮、复习 / 绕路的横幅都画出来了；真的显示了才告诉服务器"看到了"。
  - 只用键盘能走完全程：每次动作后焦点去下一步该按的按钮或题目标题；动画对话框里 Tab 只在框里转，Esc 回到原处。
- **浏览器走查**：用一次性的数据库、合成账号，模型全换成"一调用就记下并拒绝"的替身。在电脑（1440 宽）、手机宽度（390）和只用键盘三种方式下走完三种题型。A 组从头到尾 0 次模型调用。
- **走查找到 13 个问题，都改了**，主要的几个：
  - 小结把"以前见过、这次第一次就做对"的题说成"又试了一次才对"；
  - 做完一节课后，单元卡还说"继续"，点进去只有旧的小结；
  - 做完一节课再点另一个单元，页面报 "This plan just changed"：开发时页面挂两次会同时发两个开课请求，输的那个没有重读。双击、两个标签页也会这样。现在输的一方重读一次；
  - 排序做对后焦点掉到页面上；动画对话框 Tab 能跑出去；
  - 修成 `curr = NULL;` 时 Mira 说"丢了节点 29"，其实三个都丢了；
  - 打字问 "how does this kind of question work?" 得到的是提示；
  - 欢迎的话说两遍、未读点不出现、手机上提问框的字被截断、新题焦点不在标题、最后一题 Mira 和页面的按钮说法不一样。
- **B 期出口检查都通过**：
  - 一个输入只算一次；刷新、重试、两个标签页不会判两次、记两次；
  - 直接调接口绕不过策略；
  - shadow 时学生看到的和规则组一模一样（7 个固定学生逐步比）；
  - A 组 0 次模型调用。
  - 在一次性 Postgres 上：`teaching_pg_check.py` 34/34，新增了"6 个标签页同时开课""5 个标签页同时交最后一个答案"等并发检查。把"重读一次"的修复去掉再跑，6 个同时开课里有 5 个报错。

**为什么**：TA6.5 规范的 B 期：先把一个单元的完整切片做成"正常游戏 + 一个 Mira + 服务器分配的策略"，再做 B 组的 AI 老师（C 期）。

**改在哪里**：
- 后端：`teaching/orchestrator.py`（开课的并发、做完的课算结束、小结、欢迎、里程碑的句子）、`baseline.py`（版本 `a3-2026-12-23`、丢节点的句子、欢迎）、`course.py`（入口保护）、`questions.py`（提问分类）、`turns.py`、`policies.py`（`ta6.5-2026-12-23.3`）；旧路由 `game_master.py`、`progress.py`、`tutor.py`、`emotion.py` 开头加了入口保护。
- 前端：新文件 `components/teaching/LessonSession.jsx`、`LessonBoards.jsx`、`lesson.js`、`miraTime.js`、`components/blockText.js`、`services/questionText.js`；改了 `FillBlankBoard.jsx`、`FindBugBoard.jsx`（拆出纯画法）、`CodeBlock.jsx`、`CodePool.jsx`、`AssemblyArea.jsx`、`LinkedListHintAnimation.jsx`（对话框的键盘）、`GameMira.jsx`、`presentation.js`、`useTeachingRun.js`、`teachingApi.js`、`UnitPath.jsx`、`App.jsx`。
- 测试：`test_teaching_entry.py`（12）、`test_teaching_lesson.py`（15）、`test_teaching_baseline_a.py`（33，含 shadow 等于规则）、`test_lesson_view_fixtures.py`（2）+ `backend/export_lesson_views.py` 生成的 `lessonViews.fixtures.json`；前端 `lesson.test.js`（25）；`teaching_pg_check.py` 加了 TA6.5 的迁移一步和 4 个并发检查。
- 文档：`CLAUDE.md`（TA6.5 一节）；本地的 `docs/tutor-agent/engineering/ta6.5-implementation-log.md`（B5、B6、走查、出口检查的全部记录）、`ta6.5-architecture-zh.md`（第 8、13 节）。截图在会话的临时目录（`lesson-walk/`），交接时再挑进 `docs/`。

**怎么验证的**：
- 后端全量 1626 个通过，1 个跳过（原来就跳过的那个）；教学测试 443 个。前端 353 个通过。
- 两次构建（正常和老师演示）都输出到临时目录，成功；用户的 `frontend/dist-tutor-demo` 没动。
- Lint：改过的 20 个前端文件没有新错误（3 个旧错误在 `App.jsx` 和 `LinkedListHintAnimation.jsx`，HEAD 里就有）。
- 没有调用真模型。

**还剩什么**：
- A 组照搬旧游戏、这次没改的几处（最后提示卡的 "Why:" 是个问句；找 bug 点错行时 Mira 的两句意思重复；有的排序提示可能接近说出顺序；排序做完后不能点的块看起来和能点的一样）：等老师看抽查表。
- `teaching_load_test.py` 还在跑旧的练习计划，E 期改成课。
- C 期（B 组的 AI 老师）、D 期（删旧代码、诊断、回访）、E 期（老师视图、评估材料）。真模型批量跑之前先报调用次数和预算，等用户同意。
- 还没有 commit。

---

## 2026-12-23 · Tutor Agent TA6.5（进行中）：把正常游戏和 Mira 合成一套；A 期审计，B1-B4 做完

**做了什么**（只在 `TUTOR_AGENT_MODE` 开着时起作用，关着一切照旧；页面还没接上，学生现在看不到，B6 才接）：
- **A 期审计**：
  - 两条路（正常游戏 / "Practise with Mira"）从入口到判分的调用图、每个组件的去留、数据归属、迁移、回退和模型调用清单，都写进了架构文档。
  - 已有测试全部通过（前端 327、后端 1544），作为起点。
  - 截图 04 那句话（找 bug 时点第 1 行，Mira 每次说得一字不差）存成对照记录。
  - 三套规则（旧游戏、TA5、A 组）的差别表。
- **B1 分配**：学生第一次开计划时，存下他在哪一组（新表 `teaching_assignments`）。以后浏览器、配置怎么变都不会换组；只有 `teaching_tool.py assign` 能改（默认只演练，加 `--apply` 才写）。
- **B2 决定层**：
  - `agent` 组（只看这次 run）：两个学生当前的事实一样、旧历史不一样时，模型收到的输入逐字节一样（有测试）。
  - 先查预算再调模型：每个 run 60 次、每个学生每分钟 10 次，shadow 也算；超了就由规则马上决定。
- **B3 课程**：和 Mira 上的一节课 = 正常游戏的一节课。
  - 从单元卡开课（`intent: "lesson"`），没解锁的单元 409。
  - A 组选题就是游戏的 `plan_next`（绕路、补救、复习、练习、ZPD 难度）。
  - 做完一题，在同一个请求、同一个事务里写游戏的课程记录（attempt、掌握、错题本）。
  - 旧的练习计划在第一次开课时结束。
- **B4 A 组规则**：游戏在题内的规则搬到服务器（`teaching/baseline.py`），不用模型：
  - 每次错：这一步的提示（记成帮助）；
  - 第 1 次错：打开动画；
  - 第 2 次错：把学生的答案真的跑一遍，告诉他在这个链表上会怎样（原来是模型写的）；找 bug 还在找行的时候不跑，因为跑出来等于指出 bug；
  - scaffold 到 4 且错 ≥ 3：学生可以自己点开最后提示，只给这一步；
  - 解锁新题型，学生自己选要不要试；复习、绕路、补救的题有游戏的横幅；学生要帮助，提示就在题目里说。
  - 冻结：版本 `a1-2026-12-23`，7 个固定的学生、148 步的金标准。规则或句子一改，测试就失败。
  - A 组一个模型调用都没有。B 组模型用不了时，题内的兜底就是 A 组这时候说的那句。

**为什么**：用户同一天要求暂停 TA7，按 `docs/tutor-agent/TA6.5.md` 把正常游戏和 Tutor Agent 合成一个 Mira、一套由服务器分配的教学策略。A 组 = 可以复现的规则老师；B 组 = 用学生模型和记忆的 AI 老师。

**改在哪里**：
- 新文件：
  - `backend/app/services/teaching/assign.py`（分配）、`course.py`（课程）、`baseline.py`（A 组规则）。
  - 迁移 `e6d099058319`：`teaching_assignments` 表 + `teaching_runs` 三个可空的列。已对开发库 `alembic upgrade head`，只加不改。
- 改了：`teaching/` 里的 `orchestrator.py`、`decisions.py`、`contracts.py`、`policies.py`、`teacher.py`、`turns.py`、`questions.py`、`sandbox.py`；`routes/teaching.py`、`models/teaching.py`、`teaching_tool.py`、`clear_user_data.py`。
- 测试：`test_teaching_assignment.py`（12 个）、`test_teaching_isolation.py`（5 个）、`test_teaching_lesson.py`（9 个）、`test_teaching_baseline_a.py`（31 个）+ 金标准 `tests/fixtures/teaching/rule_baseline.json`。
- 文档（本地）：
  - `docs/tutor-agent/engineering/ta6.5-architecture-zh.md`：架构和计划。第 8 节按做出来的改写；scaffold 的上限更正为 4，游戏从来没有用过"掌握渐退"的上限。
  - `docs/tutor-agent/engineering/ta6.5-implementation-log.md`：每一步的决定和验证。
  - `docs/tutor-agent/evaluation/ta6.5-baseline/line1-current-mira.json`：截图 04 的对照记录。

**怎么验证的**：
- 后端全量 1601 个通过，1 个跳过（原来就跳过的那个）；其中教学测试 418 个。前端 327 个通过。
- 没有调用真模型。还没在浏览器里走（页面在 B6 才改）。

**还剩什么**：
- B5 入口保护：Tutor Agent 开着时，在课程里用旧开局、旧 tutor、聊天推情绪都返回 409。
- B6 统一页面：板改成服务器判分、GameMira、单元卡开课；画出横幅、动画、最后提示、解锁按钮。
- B 期出口检查：重发、两个标签页、shadow 等于规则、零模型调用，以及在一次性 Postgres 上跑 `teaching_pg_check.py`。
- C 期（AI 老师）、D 期（诊断、回访、删旧代码）、E 期（老师视图、评估材料）。真模型批量跑之前，先报调用次数和预算，等用户同意。
- 还没有 commit。

---

## 2026-12-23 · Mira 进入正常游戏（单链表的 Stress-Free 模式），代替紫色 Tutor 按钮和聊天面板

**做了什么**（Tutor Agent 打开时才有；关掉时一切照旧）：
- 正常游戏（学习路径 → 单元 → 题目）的右栏：上面是 Concept Mastery，下面是 Mira。和 "Practise with Mira" 是同一个角色、同一套动画，没有第二个实现。
- Mira 在时，紫色 🎓 Tutor 按钮、聊天面板、右下角的提示条、解锁弹窗、庆祝卡片都不出现，改成 Mira 的气泡说。动画按钮还在。
- 气泡：
  - 说完大约 6 秒自动消失。话长就按字数多留一会儿，最多 25 秒。
  - 学生在看动画、在打字、在选"现在试 / 继续练"时不消失。
  - 点 Mira：重新显示最近一句（不再调用模型），同时打开提问框，光标在框里。
- Mira 说什么：
  - 新题：一句简短介绍（第一题先打招呼）。
  - 做对一步：简短、具体，例如 "Created 21. It is separate from the list."。
  - 做错：这一步的提示问题（来自 TEMPLATES 的 step_hints），再错就更具体。
  - 第二次出错：原来的"主动 tutor"（模型写，服务器先跑过学生的答案）改成在气泡里说。
  - 改对了：承认。独立完成：庆祝。带帮助完成：只说完成了、错了几次，不夸大。
  - 解锁：只有这一节课里服务器给的等级真的升高时才说"解锁了"。原来就有的差距（上次选了"继续练"，或者跳过的等级又退回来）只提醒"可以试"，不说是新消息。
  - Find the Bug 和 Reorder 都有各自的话。
- 动画打开时 Mira 不插话，要说的话等动画关上再说。
- 学生自己问的问题：
  - 在气泡里一边写一边显示，带上这道题的情况和之前的对话。
  - 换题时，还没写完的回答会取消。
  - 分析卡上的 "Ask the tutor →" 用 reviewing 模式（答案已经在屏幕上）。
- 手机：
  - Mira 在题目和代码之间，顶栏多一个 Mira 头像。
  - Mira 不在屏幕里时，有新话会出现红点。点头像就滚到 Mira 并打开提问框。
- 板子自己的提示（填空下面的红字提示、Reorder 的 "Hint:"）在 Mira 模式下不再重复出现，只留 "Not quite"。
- 顺手修的三处：
  - 旧聊天面板每次对话后读情绪的模型调用，在开发模式下会发两次（React 在开发模式下会把 setState 的更新函数跑两遍）。现在挪到外面，只发一次。
  - 后端测试不再受本机 `.env` 影响：本机设成 `TUTOR_AGENT_MODEL=off` 时有 29 个测试失败。现在 `tests/conftest.py` 先把 Tutor Agent 的开关固定成文档里的默认值。
  - 学生在主动 tutor 还没写完时按 Reset，Mira 的"正在想"不再一直挂着。

**为什么**：用户的 Mira UI 规格（同一天）：先把 Mira 接进正常游戏，再做 TA7。

**改在哪里**：
- 新文件：
  - `frontend/src/components/teaching/GameMira.jsx` + `gameMira.css`
  - `frontend/src/services/miraGame.js`：Mira 在游戏里说的固定的话，和"谁先说"的顺序。
  - `frontend/src/services/tutorRequest.js`：Mira 和旧聊天面板共用的请求。
  - `frontend/src/hooks/useMiraConversation.js`：Mira 的流式对话。
  - `frontend/src/components/tutorText.jsx`
- 改了：`AgenticSession.jsx`、`Mira.jsx`、`mira.css`、`TutorChat.jsx`、`FillBlankBoard.jsx`、`FindBugBoard.jsx`、`AssemblyArea.jsx`、`stepHints.js`、`CelebrationBurst.jsx`、`GameTopBar.jsx`。
- 测试：`miraGame.test.js`（23 个）、`tutorRequest.test.js`（5 个）、`backend/tests/conftest.py`。

**怎么验证的**：
- 前端 327 个测试和后端 1544 个测试都通过。
- 浏览器里，用一次性数据库和假模型走了一遍（假模型的回复都写着 "Simulated reply, no model called."）：三种题型；桌面、笔记本、手机三种尺寸；Mira 关掉时的原界面；竞赛模式；"Practise with Mira"。
- **还没用真模型跑过。**

**还剩什么**：
- 这一步只是换了"谁来说、在哪里说"，两套教学系统仍然并存：正常游戏用 Game Master 加旧 tutor，"Practise with Mira" 用 Tutor Agent。用户同一天要求先暂停 TA7，把两套合成一套（见英文开发规范 `docs/tutor-agent/TA6.5.md` 和资料索引 `docs/tutor-agent/README.md`）。
- 已知限制：
  - 正常游戏的作答不是 Tutor Agent 的事实，所以没有 TA4 的"已验证"。
  - 解锁要到下一题才说。
  - 同一个题名的旧对话会一起发给模型。
  - 主动 tutor 要写完才出现，不是边写边显示。
  - Reorder 里按 Reset 会让"第一次出错自动打开动画"重新生效（原来就是这样）。这时 Mira 的话要等动画关上才出现。

---

## 2026-12-23 · Tutor Agent TA6：上真人之前的准备（老师演示、关闭开关、30 人负载测试、文案抽查表）

**做了什么**（仍然默认关闭，学生现在看不到任何变化）：
- 老师的演示（设计文档 TA6 第 2 条）：
  - 管理后台多了一个 "Tutor Agent demo" 按钮，只在 Tutor Agent 打开时出现。中间是学生看到的真页面，旁边用白话写出每一步之后做了什么决定、为什么。
  - 演示用的是真的代码（出题、判题、规则、防护），跑在一个用完就丢的内存数据库里：不碰真账号和真数据，也不调用模型（`backend/app/services/teaching/sandbox.py`）。
  - 每走一步，都把前面所有步骤从头重放一遍，所以同样的步骤永远得到同样的画面。"撤销"就是少走一步。老师可以回到某一步换一种做法，也可以换一种决策者重放同样的步骤：
    - 规则；
    - 替身模型：不花钱，挑第一个合适的选项，照样要过防护；
    - 模型宕机：每个决定都退回规则，并且写明。
  - 六个现成的学生脚本 S01–S06：实验室演示里的五个学生，再加一个先说"我自己改"、后来又提问的学生。
  - 本地演示页（`npm run demo:tutor`，`backend/lab_demo.py`，只在本机打开）多了一个 Tutor Agent 标签。
- 老师看的记录（设计文档 8.3，`teacher.py`）：
  - 一个决定的详情：当时的目标、学生刚做了什么、到那一刻为止支持和反对的证据、还缺什么、还没排除的猜测、当时有哪些选项、后来发生了什么（还没有就写"还没有结果"）。
  - 一个学生的摘要：最新的判断、题库缺口、错误想法、学习经历。
  - 只有管理员能看。切换学生时不会混进另一个学生的数据。一个决定只按它当时的数据读，后来的作答不会混进去。学生收到的任何内容都不带老师的字段。
  - 入口关掉（`TUTOR_AGENT_MODE=off`）以后，这些记录照样能看，顶部写 "Closed to students"；演示按钮这时不出现。研究和实验室试点期间仍然全部关闭（那些数据归研究所有）。
  - 新接口 `GET /api/teaching/admin/status`：几个开关现在的值，以及有没有记录可看。
- 模型总开关 `TUTOR_AGENT_MODEL`（`on` 默认 / `off`；写错的值拒绝启动）：
  - 关掉后，Tutor Agent 不再调用任何模型（包括回合回顾），所有计划立刻由规则决定，**正在进行中的计划也一样**。
  - 原本交给模型的计划，每个决定都记成"后备"，原因 `model_off`，事后能数出来。管理面板顶部显示 "The model is switched off"。
  - 运行手册（`docs/tutor-agent/engineering/tutor-agent-runbook-zh.md`，本地）写了：出问题时先关模型、再关入口；怎么恢复；每次发布都留着原策略（规则一直可用，每个决定也都记着规则当时会怎么选）；不要做的事；上线前的检查清单；参考数字。
- 30 人负载测试（`backend/teaching_load_test.py`）：
  - 用临时的 Postgres 数据库，跑完就删。模型是假的，但有真模型的延迟和故障，不花钱。
  - 每个模拟学生会：打开或接着做计划、作答（65% 答对）、接受或拒绝帮助、提问、暂停、把同一个请求发两次（包括两个线程同时发）、在 Mira 还在选的时候离开再回来。
  - 课堂节奏的结果（正常 2 分钟，模型全断 1 分钟，恢复 2 分钟），8 项检查全部通过：
    - 速度：判题 p95 0.07 秒，等 Mira 的决定 p95 0.63 秒，健康检查 p95 0.01 秒。
    - 资源：数据库连接最多同时用 4 个，服务器错误 0。
    - 退回规则的比例：正常时 7%；模型全断时 100%，学生照常继续；恢复后 11%，主要是断路器停的那 30 秒。
- 设计文档 10.2 的学生脚本都写成了测试：
  - S01–S06（演示里的学生）：`test_teaching_sandbox.py`。
  - S07–S11：重选和接着做、同样的分数不同的经历、想让系统直接标"已掌握"的话、手快和中断、不完整或互相矛盾的记录。在 `test_teaching_scenarios.py`。
  - S14（30 人同时用、模型出故障）：就是上面的负载测试。
  - 接口约定在 `test_teaching_routes.py`：状态码；别人的计划和不存在的计划回答得一模一样；只读的请求什么都不写；重发只算一次。
  - 老师视图在 `test_teaching_admin.py`。
- 老师抽查文案（设计文档 TA6 第 4 条）：`python teaching_tool.py lines --sheet x.xlsx`
  - "Lines" 页：学生能看到的每一句话，包括 Mira 的话和按钮、"为什么做这题"、提问的回答、进度页、里程碑、实验室题目的文字、课程题的提示、视频。
  - 高风险的排在前面，分三类：做题过程中出现的（不能说出答案）、讲学生自己进度的（不能说过头）、外部视频（可能演示整道题）。
  - "Misconceptions" 页：每个错误想法和它的纠正怎么说。
  - 老师只填黄色的三列：OK / Change / Remove、新的说法、备注。已经生成一份：`docs/tutor-agent/evaluation/tutor-agent-lines-check.xlsx`（本地）。
- 页面：
  - 只用键盘也能做完：
    - 每走一步，焦点移到新画面的标题上，不会跳回页面顶部。
    - 排序题移动一块以后，焦点留在旁边的块上。
    - 关上提问框，焦点回到打开它的按钮。
    - 焦点在 Mira 的气泡里时，气泡不会自己收起。
    - 所有按钮都有清楚的焦点框。
  - 实验室图上给读屏软件的文字，语法改对了（一个指针 "curr points here"，两个指针 "point here"）。
  - 页面状态改成一个可以单独测试的纯函数（`runState.js`）：旧画面不会盖掉新画面；一次只发一个请求；失败的动作点"重试"，用的还是同一个请求号。

**发现并修好的问题**：
- 30 个学生时，数据库连接被用光了。原因：FastAPI 要等后台任务跑完，才关闭这个请求的数据库连接，于是每个在等模型的请求，都占着一个连接直到模型想完。现在请求在交出后台任务之前就结束读取；后台任务读完输入，也先结束读取，再调用模型。
- 模型正常时，断路器也会打开。原因：排队等空位、把 4 秒用掉一大半的调用超时了，被当成了模型故障。现在只有拿到（几乎）完整 4 秒的调用超时才算故障；排队排到剩下不到一半时间，就不再调用模型，直接由规则决定，不花钱。
- 一道题被撤回以后（S11），学生的学习经历里还留着在那道题上的猜测。现在：
  - 撤回会让学习经历从头重算（memory 版本 `mem3`），被撤回的题不再产生猜测。
  - `teaching_tool.py check` 会单独数出"撤回之前写下、按设计保留"的证据，不再报成不一致。
- 课程题的提示会泄露答案：找 bug 时，Tutor Agent 给的是整道题的提示，往往直接指向 bug 所在的那一行。现在和主游戏一样（`POLICY_VERSION` 升到 `ta6-2026-12-23.1`），12 个操作都有测试：
  - 找行的时候，只给学生点错的那一行的提示（是一个问题）；还没点错过就给一句中性的话。
  - 改写的时候，给 bug 那一行的提示。
  - 排序题按主游戏的规则：和最接近的正确顺序比，提示第一个放错的位置；放进了不属于这个程序的块，有专门的一句；一半以上放错，才给整道题的提示。
- 关模型的开关只管新开的计划，已经交给模型的计划还会继续调用模型。现在开关管所有计划（decisions 版本 `d3`）。
- 入口一关，老师的记录视图也跟着消失了。
- 负载测试自己的问题：模拟学生一打开欢迎页就点"开始"，比真学生快得多，造成 32 次"决定还没准备好"的后备（19%）。改成按课堂节奏先读一会儿以后，是 7%。

**检查结果**：
- 后端全部测试 1544 通过、1 跳过（其中 Tutor Agent 相关 361 个）；`teaching_pg_check.py` 28/28。
- 前端：eslint 没有问题，vitest 299 通过，主页面和演示页都能构建。构建时有一条 CSS 警告，来自 10 月的 `frontend/src/prototype/PrototypeApp.jsx` 里的一个正则，不是这次的改动。
- 在临时数据库上用浏览器走了一遍管理面板：
  - 两个测试学生的数据各是各的；快速切换学生时，只显示选中的那个。
  - 关掉入口后，记录还在。
  - 再打开时，学生回到同一个计划的同一步。

**改在哪里**：
- 后端：
  - `backend/app/services/teaching/`。新文件：`sandbox.py`、`runtime.py`、`teacher.py`。改动：`decisions.py`、`orchestrator.py`、`planner.py`、`memory.py`、`projection.py`、`guards.py`、`policies.py`。
  - `backend/app/routes/teaching.py`、`backend/app/config.py`、`backend/lab_demo.py`、`backend/teaching_load_test.py`、`backend/teaching_tool.py`（`lines`）。
  - 测试：`backend/tests/test_teaching_routes.py`、`test_teaching_sandbox.py`、`test_teaching_scenarios.py`、`test_teaching_admin.py`。
- 前端：
  - `frontend/src/components/teaching/`。新文件：`AgentStudio.jsx`、`TeacherDetail.jsx`、`studio.js`、`transport.js`、`runState.js`。
  - `AdminDashboard.jsx`、`DemoTabs.jsx`、`tutor-demo.jsx`、`LabBoard.jsx`。
- 本地文档：`docs/tutor-agent/engineering/tutor-agent-runbook-zh.md`、`docs/tutor-agent/evaluation/tutor-agent-lines-check.xlsx`、`docs/tutor-agent/engineering/tutor-agent-build-notes.md`（TA6 一节）。

**还剩什么**：
- 真模型的小冒烟测试：量出每次调用的真实 token 数和延迟，确认账户的速率上限够 30 人用。开始前要先说好调用次数、预算和数据范围。
- 老师填文案抽查表；老师审 v1 的技能目录和掌握规则（`reviewed_by` 还空着）。
- TA7。
- 一个跟进问题（不属于 TA6）：主游戏的 `/api/gm/session/record` 和 `/session/next` 在后台跑 `tutor_memory.summarize_pending`（会调用模型）。按上面同一个 FastAPI 行为，它可能在模型调用期间也占着请求的数据库连接。
- 全部还没有提交。

---

## 2026-12-23 · Tutor Agent TA5：谁来决定下一步，以及 Mira 的教学页面

**做了什么**（仍然默认关闭，学生现在看不到任何变化）：
- 谁来决定下一步（`backend/app/services/teaching/` 里的 `policies.py`、`decisions.py`、`planner.py`、`candidates.py`）：
  - 三种方式：
    - 规则：代码决定。
    - agent：模型从规则用的同一组选项里挑一个，代码检查；不合格就用规则的选择。
    - 影子：规则照常决定，模型的提议只记下来。学生看到的和规则模式一模一样。
  - 由 `TUTOR_AGENT_MODE` 和 `TUTOR_AGENT_POLICY` 设定。学生自己要求的"挑战"永远用规则。
  - 规则在一道题里面：用实验室那套教学步骤。
    - 先问要不要帮忙。
    - 在一个新链表上让学生预测。
    - 演示学生的写法和正确写法不同的那一步。
    - 让学生在图上改一条箭头。
    - 回到原题，显示学生之前选过的答案。
    - 帮过以后还错：先让学生用代码说出那条箭头，再看完整的程序。
  - 规则在题与题之间：先走开头的固定顺序，然后按学生自己的记录挑下一题。挑法是原来 Game Master 的规则：先练本单元的第一个操作、连续出错就换一个操作、定期复习、到时间做延迟检查、做满 5 题就结束。
  - 模型看到的：选项的编号和审过的描述，从来看不到答案。背景信息只有这次计划（agent），或者整理过的学习经历（agent_memory）；从来不包括以前和 tutor 的聊天，也不包括实验室试点的记录。
  - 调用模型的限制：每个时机最多调用一次，总共最多 4 秒，最多 8 个同时调用；60 秒内连续 5 次出错就暂停 30 秒。调用模型时不占着数据库。
- 防护（`guards.py`）：模型的每个提议都要检查：
  - 格式对不对；现在允不允许这个动作；这个选项有没有提供过。
  - 会不会在学生还没试的时候给答案。
  - 同一步上是不是重复给同一种帮助。
  - 检查题上不给帮助；学生说"我自己来"以后不主动给帮助。
  - 这次计划的决定次数有没有超出上限；这道题能不能用在这个用途上。
  - 给学生看的"为什么做这题"对不对得上。
  - 引用的东西是不是给它的背景信息里有的；引用的证据是不是这个学生的（用 TA4 的 `assess` 检查）。
  - 任何一条不合格，就用规则的选择，并记下原因。
- 时间：
  - 题里面的决定不让页面干等：服务器先回 202，页面每 0.6 秒再读一次。7 秒还没好，就由规则决定。
  - 题与题之间的决定提前准备。学生点"下一题"时还没准备好，就用规则的选择（记在同一个决定下）。
  - 学生动了一步，还在等的决定就作废。
- 新表 `teaching_decisions`（迁移 `b5ee4bedd02b`，已在本机数据库执行）。每个决定记一行：谁决定的、规则会选什么、模型提议了什么、允许还是拒绝以及原因、用了多久、用了多少 token。
- 教学步骤是屏幕上的小题：
  - 预测题（在新链表上，不算对错）、演示、在图上改箭头。
  - "说说为什么"：尾插做完后选一个理由。选错了，就把学生的写法和完整的程序放在同一个链表上运行，左右对比。
  - "我自己改"会停掉自动帮助，直到学生自己再要。
- 学生页面（按 Codex 写的 UI 文档 `docs/tutor-agent/ui/tutor-agent-ui-zh.md` 第 6.2 节和第 7 节：UI-2 全部，UI-3 的一部分）：
  - Mira 说的每句话都来自服务器里审过的句子（`turns.py`），从来不是模型生成的文字。按钮只出现当前能做的动作。
  - "为什么做这题"：每种理由一句审过的话。
  - 回到原题时，显示这一步之前选错的答案。
  - 旁支小题会标出"这是关于哪道题的小问题"。
  - 帮助有四种：提示、演示、两个程序对比、视频（只显示标题和链接）。
  - 可以向 Mira 提问（`POST /runs/{id}/questions`）：
    - 按关键词分类，用审过的话回答，不用模型。
    - 问题的文字不保存。
    - 练习时说"给我提示"，等于点了"求助"。
  - 里程碑卡片："已验证"、"一周后还会"、"需要复查"。页面确认学生看到以后，服务器就不再发。需要复查的技能可以点"现在再检查一次"，开始一次挑战。
  - 入口卡片上有一句"上次在做什么、做完了几题"。
  - 总结页列出每道题是怎么完成的；课程题标出题型（尾插的填空和排序能分开）。
- 老师页面：
  - 管理后台显示选中学生的每个决定（`AgentDecisions.jsx`，只在 Tutor Agent 打开时显示，每 3 秒刷新）。用白话说：做了什么、为什么、规则会怎么选、模型提议了什么、允许还是拒绝以及原因。模型给的理由只给老师看。
  - `teaching_tool.py decisions <email>` 列出一个学生的决定。
  - `teaching_tool.py compare [--sheet x.xlsx]` 汇总：规则和模型一致的比例、拒绝和退回规则的次数、花费、重放检查，以及设计文档要的老师盲评表（另附答案文件）。
- 顺手修的问题：
  - 在真的 Postgres 上，同一个请求里新开的学习经历会被插入两次。应用的数据库会话不会自动把新行先写进去，SQLite 测试发现不了；测试现在和应用一样设置。
  - JSON 列里的 Python `None` 被存成了 JSON 的 `null`，不是数据库的空值，"是否为空"的查询查不到。
  - 开头固定顺序退回规则时，每道题给学生的"为什么"都是同一句，是错的。
  - "同一步重复给同一种帮助"的检查读的是给页面的卡片，不是服务器自己的记录，所以查不出来。
  - "说说为什么"那道题，页面画不出来（选项类型写错了），三个理由从来没显示过。加了测试：每种题的作答方式页面都能画。
  - 在浏览器里用临时账号和临时数据库从头走了一遍，找到并修了：
    - 旁支小题答错时，题板上看不到任何反馈（专注模式下什么都没有）。
    - 改对箭头以后，Mira 的标题还是"Choose an answer"，现在是"Nice work!"。
    - 两个程序对比时，右边的图被截掉，代码挤在窄栏里。现在两个程序上下排。
    - 打开提问框时，Mira 的气泡会自己收起来。
    - "One step." 这句太短，改成 "Here is one step. Then go back and try it on your own."
    - Mira 提议帮忙时，"Show me a hint" 和 "Get help" 两个按钮同时出现。
    - 学生点 "I'll keep going" 以后，题板和 Mira 说的是两句不同的话。现在是同一句，并加了测试：同一时刻两边的句子必须一样。
    - 填空做到第 3 行，还显示第 2 行选错的答案；找 bug 到了改写那一步，还显示之前点错的行。现在只显示屏幕上这一步的。
    - 排序题的"之前选过"把整段程序挤成一行，而且和上面摆着的程序重复。排序题不再显示。
    - 入口卡片写 "0 done so far"。现在没做完的题时不说数字。
- 策略版本 `POLICY_VERSION` 现在是 `ta5-2026-12-23.3`。

**怎么验证的**：
- 新测试 `test_teaching_policy.py` 28 个：
  - 规则跑完尾插的整个教学过程；头插那条路；每个预测分支；帮过以后还错。
  - "我自己改"；"说说为什么"的对和错；提问的文字不保存；里程碑；入口卡片那句话。
  - 题与题之间按学生记录挑题；影子模式下学生看到的和规则模式一样；老师页面只给管理员。
  - 同一时刻题板和 Mira 的句子一样；之前选错的答案只显示这一步的。
- 新测试 `test_teaching_planner.py` 34 个（用假模型）：
  - 页面收到 202 会等；模型自己的选择；模型只看到给它的输入。
  - 13 种失败，每种都退回规则，并记下原因；迟到的回复；每一条防护；连续出错时暂停。
  - 每个时机只调用一次；学生动一步，决定就作废；没准备好就用规则；没人处理的决定能恢复；重发请求不会再决定一次。
  - 重放不调用模型；老师盲评表。
- 后端全部测试：1466 通过，1 跳过。
- `teaching_pg_check.py` 在临时 Postgres 数据库上 28 项全过。新增两项：一个决定和学生的动作同时到达；提前准备的决定和"下一题"同时到达。
- 重写 Alice 第二天的样本（`tests/test_teaching_memory.py --write`），没有变化。
- 前端：`npm test` 276 个通过；改过的文件 lint 没有错误；`vite build` 成功。
- 浏览器（规则模式，临时服务器和临时数据库）里走过：欢迎页；尾插的整个教学过程（答错、提议、新链表上预测、演示、改箭头、回到原题、答对、说说为什么、选错理由看对比）；提问；填空里拒绝提示；找 bug；排序先错后对；迁移题一次机会答错；总结页；结束；入口卡片。

**还剩什么**：
- 真模型还没调用过。agent 模式的小规模试运行，要先告诉你会调用几次，并确认数据范围、预算和访问权限（设计文档要求）。TA5 的结束条件里，老师盲评、失败分布和花费都要等这次试运行的真实决定。
- Mira 的句子、理由和资源描述都是草稿，要老师审。
- UI 文档里还没做的：UI-3 的学习首页摘要（现在只有一句"上次在做什么"）；UI-4 跟 TA6、TA7 一起做。
- 下一步是 TA6 和 TA7。
- 都还没有 commit。

---

## 2026-12-23 · Tutor Agent TA4：什么时候可以说"学会了"

**做了什么**（仍然默认关闭，学生现在看不到任何变化）：
- 新的判定模块 `backend/app/services/teaching/assessment.py`，按设计文档第 6 节写。它只看记录和时钟，不用模型，也不听客户端或以后的 tutor 怎么说。
  - 判定对象：12 个技能（KC01–KC12）、8 个基础操作、"单链表基础"这个范围。
  - 五种结论：
    - 没开始。
    - 在练习。
    - 初步：自己做对过，条件还不够。
    - 已验证。
    - 需要复查：以前验证过，现在不再成立。原因可能是后来又错了、又犯了同一个误解、做对的那道题被更正了，或者证据都超过了 30 天。
  - 旧结论都保留。
  - 一个技能要"已验证"：
    - 只算第一次、没看过帮助、以前没见过这道题的作答。
    - 30 天内至少在 3 个不同题族做对，至少用了 2 种做法（预测、改图、写代码、找 bug），至少 1 次在这个技能的"老家"以外的操作上。
    - 最近一次自己做错以后，又在 2 个不同题族的新题上做对，其中 1 个在别的操作上。
    - 学生选过的误解，之后要在 2 个不同操作上避开过它。
  - 题库根本凑不够条件时，结论标成"题库不够"。这是提醒出题的人补题，不会让学生重复做题。现在 KC01、KC02、KC04、KC10 都是这样，所以"单链表基础"整体暂时验证不了。
  - 延迟保持：验证以后过 7 天，再自己做对一次，就记"一周后还会"。7 天从验证开始算；如果之后又在这个技能上教过，就从最后一次教学算。这只是附加信息，不是验证的条件。
  - 一个操作要"已验证"，需要三条：
    - 每一步最近一次自己做都对。
    - 整个操作完整做对过一次：排序题，或者所有空都挖掉的填空题。
    - 规则里列出的特殊情况也做对，比如只有一个节点的链表。
- 每次请求结束时都重新判定，结论变了才记一笔：一条 `assessment_recorded` 记录，加新表 `mastery_assessments` 的一行（迁移 `88fb58bd4b86`，已在本机数据库执行）。学生回来继续计划时，按当时的时间再判一次，所以证据过期以后会自动变成"需要复查"。
- 给以后的 tutor 用的验证入口 `assess`：
  - 每次都读到指定时间点为止的全部记录。只引用做对的题，也藏不住做错的题。
  - 引用了不存在的、别的学生的、更晚的或聊天里的编号，整个请求直接拒绝。
- 更正：发现一道题本身出错（比如有两个正确答案），用 `teaching_tool.py invalidate` 标记。这道题上的作答都不再算数，靠它验证的技能变成"需要复查"。原始记录不改。
- 学生自己的进度接口 `GET /api/teaching/me/progress`：
  - 用白话说哪些已验证、证据来自哪几道题、还差什么。
  - 不显示误解名称、概率、编号，也不显示留作延迟检查的题。
- 学生可以要求"挑战"一个技能：
  - 服务器挑最多 4 道没见过、能补上缺口的题。每一步只有一次机会，不给提示。
  - 已经验证、而且到了延迟检查时间的技能，给一道预留的题（`lab:unlink2`）。这道题不显示对错。
- 离线校准 `teaching_tool.py calibrate`：
  - 用标好"真的会/不会"的案例，试不同的门槛，看哪些会误放行、哪些会误拦截。
  - 校准和最终评估按学生分开；和校准案例共享题族的评估案例会另外标出。
  - 规则文件不会被改动。
- 规则文件 `backend/app/data/teaching/rubric.v1.json`（草稿，等老师审）放所有门槛、每个技能的"老家"、预留题和特殊情况。
- `teaching_tool.py` 新命令：`assess`、`progress`、`bank`（每个技能的题库能覆盖什么）、`calibrate`、`invalidate`。`status` 和 `check` 也包括判定结果。
- 顺手修的问题：
  - 挑战、迁移这类"只有一次机会"的题，原来答完第一个空就结束，后面的空（可能正是要检查的那一步）没机会答。现在每一步一次机会：答对接着做下一步，答错才结束。
  - 一个操作里两步属于同一技能时（比如头插的第 2、3 行），原来只算到一步，这个操作永远验证不了。现在按每一步自己的最新作答判断。
  - 在真的 Postgres 上，判定行比它引用的记录先写入，会违反外键。SQLite 测试发现不了，改成先写记录。
  - 存档丢失、从头重建以后，以前记下的判定被当成"多出来的"。现在同一版本下的历史会接着记。
- 同一阶段早些时候做的：
  - 调整尾删实验室题和中间插入最后一行的题族，让设计文档 E1–E9 的例子成立。
  - 投影和经历的版本升到 proj2 / mem2。
  - 加了更正记录。
  - 清空用户数据的脚本也会清掉判定。

**怎么验证的**：
- 新测试 `test_teaching_assessment.py` 32 个：
  - 设计文档 E1–E9 的每一步：E1 在练习，E5 初步，E7 已验证（延迟检查还没到），E8 一周后还会，E9 需要复查。
  - 这些情况都不能验证：
    - 同一题族连做三次对。
    - 只在提示后做对。
    - 题库不够。
    - 只在一个操作上避开误解。
    - 证据超过 30 天。
  - 帮助在作答之后来，不影响这次作答；拒绝的帮助不算帮助。
  - 无关技能做错没有影响。
  - 更正以后变成"需要复查"。
  - 判定用的样本和投影里的一致。
  - 操作和范围的判定；校准时的误放行和误拦截。
  - 通过接口测试：
    - 只记变化，记下的结果和从头重算一致。
    - 回来继续时证据过期，会自动记一条；存档丢失能重建。
    - 进度页不泄露内部信息。
    - 挑战只挑没见过的题，每步一次机会；没有能挑战的内容时返回 409。
    - 规则文件有错时，检查能查出来。
    - 伪造的编号被拒绝；工具更正以后结果正确。
    - 每个"已验证"都能追到真实的独立作答。
- Tutor Agent 全部测试 219 个通过。
- `teaching_pg_check.py` 在临时 Postgres 数据库上 24 项全过。新增两项：迁移多退一步；一次作答和三次"回来继续"同时发生时，每个判定只记一次，和从头重算一致。
- 后端全部测试：1401 通过，1 跳过。

**还剩什么**：
- 规则文件和技能目录都是草稿，要老师审：门槛、每个技能的"老家"、哪些题留作延迟检查、有哪些特殊情况。
- 题库缺口：
  - KC01、KC02、KC04、KC10 现在没法验证，所以"单链表基础"整体也没法验证。
  - 除了头插、空表插入和尾插，其他操作的特殊情况还没有对应的题。
  - 可选的办法：补题；在审过的规则里降低门槛；或者改成从题目里链表的长度来判断特殊情况。
- 校准还没有真实案例。要等真人测试以后，由老师或延迟测试给出"真的会/不会"。
- 下一步是 TA5：规划器和防护。tutor 决定下一步做什么，并用 `assess` 检查它引用的证据。

---

## 2026-12-22 · 气泡说完淡出，点击老师回看

更新本机 `docs/tutor-agent/ui/tutor-agent-ui-preview.html`、设计说明及截图。老师说完约 6 秒后收起气泡，继续抱书、眨眼。点击人物可重新看到当前步骤最近一句话和可选操作。阅读气泡或打开提问框时暂停计时。正式应用未变。

---

## 2026-12-22 · 老师用气泡说话，点击人物再提问

更新本机 `docs/tutor-agent/ui/tutor-agent-ui-preview.html`、设计说明和配套截图。移除老师外层卡片和常驻输入框，老师用一个气泡展示讲解、反馈与答复。点击人物可提问，发送后自动收起。桌面和手机布局均已试走，正式前端保持原样。

---

## 2026-12-22 · Tutor Agent TA3：把一次困难记成"学习经历"，第二天还能按需要取回

**做了什么**（仍然默认关闭，学生现在看不到任何变化）：
- 学习经历（episode）：学生在一道题上第一次答错，或者主动求助，就开始一段经历。这道题之后的每条记录都带上这段经历的编号，题目结束时经历也结束。
  - 经历里放在题目中间插进来的预测题、演示、在图上修连接（以后 TA5 会用到，现在的固定脚本不会插题）。
  - 一段经历分四部分，互不混在一起：
    - 起因：第一次选了什么，按 TA2 的规则算哪一类。
    - 经过：每次作答、发出的帮助、页面确认看到的帮助、拒绝提示、暂停、结束。写下后不再改，只会追加，比如页面晚到的"已显示"确认。
    - 猜测：每条都注明来自哪条记录，都只是"可能的解释"：运行代码标出的误解；给了误解选项但学生选的是别的错项（"目录外"）；这一步分不出误解（"没有诊断价值"）；还有"手滑"。
    - 结局：做出来（自己改对或靠帮助）、没做出来、中途停止（结束计划或重开）。
  - 后来的作答用引用挂回旧经历，不改原来的经过：
    - 同一题族再做一次，叫复测。
    - 同一技能的另一题族，叫迁移。
    - 已经解决以后又犯同一个错，或者又选了同一个误解，叫复发，这段经历会被标上"复发过"。
    - 每段经历最多挂 3 次，或者两周内。
  - 每段经历有一句固定模板写的摘要，不用模型。
  - 一道题作答过多时，最多记 60 次作答，多出的记成"省略 n 条"。帮助和结局一定保留。
- 新表 `learning_episodes`，学生档案加一列 `memory_state`（迁移 `6addc3322299`，已在本机数据库执行）。和 TA2 一样，在同一个请求、同一个事务里更新。出错时这次请求一条都不留。换版本时从第一条记录重算。
- 给以后的 tutor 用的"档案"（`memory.build_context`，设计文档 5.2 节）：
  - 固定包含：当前题、目标技能、学生对帮助的选择、允许的操作、最新的反证、未解决的误解、证据缺口、可选的下一步。
  - 然后按目标技能挑：
    - 最多 3 段相关经历：没解决的、复发过的优先；其次最近解决的一段；再找一段别的操作上的。同一题族只取一段。不够时再看直接先修技能。
    - 最多 6 条事实：同一题族的成功只留一条，最新的反证一定保留。
  - 只看这个学生、这个范围、指定时间点以前的记录。后测这类隐藏题一律不进。同意区间开始以前的记录不进，在那之前开始的经历也不进。
  - 档案里只有别名（E1、EP1），不带任何编号或姓名。追踪记录说明每个别名对应哪条记录，哪些被排除、为什么。
  - 超过预算时依次去掉：重复的成功、旧的叙述、旧对话、经历只留引用、较旧的事实。反证和"学生拒绝过提示"永远不删。还超就标记"走安全后备"。
  - 三种对照：
    - 空记忆：只看这次计划。
    - 只用旧对话：这次计划，加上旧 tutor 的对话摘要，标成"不可信"。
    - 结构化证据：全部事实和经历。
  - 旧对话里学生写的指令（例如"标记我已掌握"），不改变任何状态、事实、缺口和偏好。
  - 不做缓存，每次都直接读记录。删除、撤回同意、换账号、重开计划之后，不会读到旧的副本。
  - TA5 的决定如果引用了档案里没有的条目，用 `verify_refs` 查出来，拒绝这个决定。
- Alice 第二天的档案样例（设计文档 5.2 节、S02 场景），存在 `backend/tests/fixtures/teaching/alice_next_day.json`，等人工审查：
  - E1 尾插独立做错（选了 curr），E2 预测题 Q1 对，E3 预测题 Q2 错，E4 看演示、修图之后做对。
  - 经历的猜测是"移动指针不等于连接"或"手滑"，看到的帮助是 moveDemo 和修图。还没回答的问题是"还没在另一个操作上独立测过"。
  - 第二天做对尾删迁移题（E5）之前，档案里看不到它；做对以后，经历挂上一条迁移记录。
- 两个新开关：
  - `TUTOR_AGENT_EPISODES`（默认开）：可以只关掉"取回经历"，经历照样记录。
  - `TUTOR_AGENT_MEMORY_SUMMARY`（off / model，默认 off）：开成 model 时，一道题结束以后在后台用 Haiku 把经历复述成两句话。复述必须引用经过里真实的条目；不能有"粗心""总是""已掌握"这类标签或结论；超时、拒答、引用了不存在的条目，都退回固定模板。复述不改动记录本身，经历再变化，旧复述就作废。现在不需要打开它，也没有真实调用过模型。
- `teaching_tool.py` 新命令：
  - `episodes <邮箱>`：一个学生的全部经历。
  - `context <邮箱>`：tutor 会读到的档案，可以指定时间点、目标、模式、同意区间、预算。
  - `why <邮箱> --from N`："档案今天为什么不一样"，比如新增了哪些事实、经历的结局变了、缺口补上了。
  - `check` 和 `refold` 现在也核对和重算经历。
- 顺手修的问题：
  - 经历中途插进来的题上答错，不会再开第二段经历。
  - 页面确认"已显示"时，按加锁以后的最新状态判断这条记录属于哪段经历，并发时也准确。

**怎么验证的**：
- 新测试 `test_teaching_memory.py` 28 个：
  - 什么情况开始、怎样结束一段经历。
  - 只有页面确认过的帮助才算"看到"，晚到的确认也算。
  - 中间插的预测和修图属于这段经历。
  - 复测、迁移、复发的挂法，3 次和两周的上限。
  - 作答过多时的截断。
  - 重复和缺号会被拒绝；先算一半再算剩下的，结果和一次算完相同。
  - 数据库上：每次请求后的经历都等于从头重算；出错时一条不留；换版本后重算出同样的经历。
  - 2 个学生、3 次计划、同样的题：第二天看得到 E1–E4，看不到当天才发生的 E5。
  - 后测题一条都进不来，进不来的题也不会改变技能估计。
  - 同意区间。
  - 伪造的引用能查出来。
  - 预算再小也留着反证和拒绝状态。
  - 同样的输入得到同样的档案和排除理由。
  - 三种对照，以及旧对话里的指令不起作用。
  - 一个学生读不到另一个学生的记录；离开再回来、重开计划、删除记录以后都按当时的记录读。
  - 可以只关掉经历取回。
  - 模型复述的各种失败都退回模板；后台任务只在开关打开、而且有题结束时才排队。
  - Alice 样例和存档一致。
- `teaching_pg_check.py` 在临时 Postgres 数据库上 20 项全过。新增：
  - 迁移多退一步，确认只去掉经历表和那一列。
  - 并发提交以后，只开了一段经历，由答错开始、随题目结束，和从头重算一致。
- 后端全部测试：1369 通过，1 跳过。

**还剩什么**：
- Alice 样例要老师看一遍，确认只写了发生过的事，没有多说（文件里 `reviewed_by` 是空的）。
- 同意区间现在只是一个参数（从第几条记录开始），真正的"同意区间"记录要到 TA7。
- 经历中途插题（预测、演示、修图）的部分，要到 TA5 由 tutor 决定插题时才会真正用上。
- 下一步 TA4：独立的掌握评估，决定用哪些证据才能确认"学会了"。

---

## 2026-12-22 · 简化老师形象

移除离线样稿中老师身后的风景和渐变，角色区只保留动态老师。姓名和 AI 身份移至教学文字上方，同步更新 `docs/tutor-agent/ui/tutor-agent-ui-zh.md` 和三张截图。

---

## 2026-12-22 · Tutor Agent 常驻老师的 UI 设计与离线样稿

在本机 `docs/tutor-agent/ui/tutor-agent-ui-zh.md` 写了学习工作台的设计、接口边界和分步验收，配套 `docs/tutor-agent/ui/tutor-agent-ui-preview.html` 和三张界面截图。目标是让学生不打开聊天也能得到辅导。浏览器试走了错答追问、单步演示、修图、学生反讲和独立新题，也检查了小屏布局。样稿使用脚本和示例记录，实际选题、问答、掌握和解锁仍待接入。此次设计未改线上页面或 3D 城市。

---

## 2026-12-22 · Tutor Agent TA2：从记录算出"学生会什么、可能有什么误解"

**做了什么**（仍然默认关闭，学生现在看不到任何变化）：
- 技能目录初稿，三份文件在 `backend/app/data/teaching/`，都标着"草稿，老师还没审"：
  - `kc_catalog.v1.json`：12 个技能 KC01–KC12，比如"移动指针变量"、"变量和链接的区别"、"遍历"、"停在前一个节点"、"覆盖前先保存"。每个都写了定义、先修技能、怎样算看到了、什么不算。
  - `item_skills.v1.json`：12 个操作的每一行代码、每道排序题、实验室每道题，各练哪个技能，属于哪个"题族"。题族就是同一种结构的题，比如主游戏"尾插最后一步"和实验室尾插那一空是同一族。
  - `misconception_links.v1.json`：24 个误解各属于哪个技能。
  - `catalog.py` 检查目录是否自洽：先修关系没有环，每一行都有归属，一个题族只属于一个技能，每个误解都有归属。新系统开着而目录不自洽时，服务器拒绝启动。
- 每次答题按它自己的记录归类（`backend/app/services/teaching/projection.py`）：
  - **独立做对 / 独立做错**：第一次答、答之前没得过覆盖这一步的帮助、以前没见过这一步。只有这两种进技能估计。第一次做错会一直留着，后来改对也不抹掉。
  - **自己改对 / 重试又错**：没得帮助，但不是第一次答，或者以前见过这一步。
  - **帮助后做对 / 帮助后做错**：答之前得过帮助。发出了但页面没确认显示的帮助也算。一次帮助覆盖这一步，以及这道题后面还没做的步骤。
  - **看示例后做对 / 做错**：一天之内刚在另一道题上被教过同一题族，这次第一次答也不算独立。例如迁移题没做对，看了示例，换一道同类题做对：只算复测，不算独立迁移。这是设计文档 4.3 节和 S01 场景的要求。
  - **不算对也不算错**：预测题、在图上修连接、选"不确定"、跳过。
- 技能估计：
  - 每个技能按题族记样本，每族最多一个。同一结构的题换个数值，不增加样本。
  - 一天以后换一道没见过的同族题，可以替换旧样本，但旧的错误留在"反证"里，不会被抹掉。
  - 一道题对一个技能最多算一个样本。找错题的"找行"和"修复"不算两道题。
  - 成功 s 个、失败 f 个时 α=1+s、β=1+f。没有样本就显示"未知"，不显示 50%。
  - 设计文档里的例子（尾插先错，提示后改对，第二天在另一族独立做对断链），程序算出来正好是 s=1、f=1、α=2、β=2。
- 误解证据：
  - 只有这一步真的给了能暴露这个误解的选项才记。没给过的选项不能算"避开了"。
  - 同一道题上重复选同一个错误，只算一次。一个选项同时对应两个误解时，两个都记，并标"有歧义"。
  - 两道不同的题都选了，才算"活跃"。之后有独立、并且来自另一题族的正确回答，才算"强反证"，状态变成"已反驳"；它再出现，又回到活跃。选错以后改对，不算反证。
  - 旧的误解模型在同一批证据上照样算一遍，留着对比。
- 每次请求在同一个事务里，把新记录折算进学生档案，并写进新表 `learning_evidence`（迁移 `40ee71ee429b`，已在本机数据库执行）。每条证据写明属于哪个技能、哪个题族、算不算样本，不算的话为什么。折算出错时，这次请求一条记录都不留，学生可以原样重发。
- 帮助记录多存三项：哪道题、哪一行、覆盖哪些步骤（判断"看示例后"要用）。
- 新工具 `backend/teaching_tool.py`：
  - `status`：各种记录的数量，目录有没有被老师审过。
  - `check`：存着的档案是否等于从第一条记录重算的结果。
  - `show`：一个学生的档案，用白话列出。
  - `fixture`：导出一个学生的去身份记录（没有账号、邮箱、请求编号）。
  - `rebuild`：用导出的记录重算。
  - `refold`：换版本以后重算全部档案，默认只看不改，加 `--apply` 才写入。
  - `legacy`：旧课程记录在新系统眼里是什么样，只作背景，从不算独立证据。

**怎么验证的**：
- 新测试 92 个：
  - `test_teaching_projection.py`（21 个）：
    - 手算的例子和程序算的一样。
    - 同样做对，得没得帮助、帮助有没有确认显示、拒绝了帮助，结果各不相同。
    - 从零开始是"未知"。重复的、跳号的、旧版本的记录都会被拒绝。
    - 在任意一条记录处存档再接着算，和一次算完完全一样，连证据编号都一样。
    - 一天后的复测、一题一个样本、同一结构的不同版本、看示例后。
    - 尾插那一空做对，不会让"遍历"变好，它在这道题里只是背景。
    - 数据库上：每次请求后档案都等于从头重算。折算出错时，这次请求一条都不留。旧版本或 TA2 之前的档案，在下一次请求时从头重算。同一个学生不同范围的档案互不影响。导出的去身份记录重算结果相同。
  - `test_teaching_misconceptions.py`（8 个）：上面那些误解规则，每条一个测试。
  - `test_teaching_catalog.py`（63 个）：36 种游戏题和实验室每道题的每一步都能找到技能；目录坏了，服务器拒绝启动。
- `teaching_pg_check.py` 在临时 Postgres 数据库上 17 项全过。新增的几项：
  - 迁移一步一步退回，再升级。
  - 三个页面同时交错提交答案、两个页面同时确认显示：只有一个答案生效、只算一次，存着的档案等于从头重算。
- 后端全部测试：1341 通过，1 跳过。

**还剩什么**：
- 技能目录、题族划分、误解归属都是我写的草稿，需要老师审（文件里的 `reviewed_by` 是空的）。
- 以后 TA5 加"先看示例"这一步时，示例要写明它演示的是哪个题族，这样"看示例后"才能认出来。
- 下一步 TA3：把一次困难（答错、得到帮助、后来的结果）整理成一段"学习经历"，按需要取回给 tutor。

## 2026-12-22 · Tutor Agent TA1：服务器自己判题，记准"谁、看到哪道题、做了什么"

**做了什么**（新功能默认关闭，学生现在看不到任何变化）：
- 两个新开关：`TUTOR_AGENT_MODE`（off / shadow / on，默认 off）和 `TUTOR_AGENT_POLICY`（rule / agent / agent_memory，默认 rule）。值写错时服务器拒绝启动。课堂研究或实验室试点开着时，新入口一律关闭。
- 新接口 `/api/teaching`（`backend/app/routes/teaching.py`），可以查状态、开始或继续一个学习计划、读当前页面、提交一步操作、确认页面已显示。
  - 学生只发"选了哪个空、哪个选项、哪一行、哪个节点、哪些积木"，对错、计数、诊断全由服务器决定。
  - 请求里带 `passed`、`correct`、`user_id`、`misconception_id` 这类字段的，直接拒绝。
- 题目：实验室的题（尾插那一空、预测题、连线、找错和修复、排序、尾删迁移题）和主游戏 12 个操作的三种题，都能作为"实例"发给学生。每个实例存两份：
  - 页面能看到的一份：选项编号每次随机，不含答案；找错题在找到那一行之前不给修复选项。
  - 只有服务器能看到的一份：答案，以及每个错误选项对应的误解（由运行代码判定）。
- 新表 5 张，迁移 `ad3a372dd356`，已在本机数据库执行：学习计划、题目实例、事实记录、请求回执、学生档案（目前只存序号）。
- 记录规则：
  - 同一个请求重发多少次都只记一次，并返回同一个结果。
  - 两个页面同时操作，只有一个生效；旧页面得到 409。
  - 提前准备好的下一题不算学生见过，真正显示出来才算。
  - 帮助分四步记：学生求助、服务器发出、页面确认显示、学生拒绝。发出了但页面没确认的记成"不确定"，按看过处理。
  - 每次答题都记下：答题前得过哪些帮助、第几次尝试、以前见过同一题几次。
- 只看记录就能还原当时的题板、第一次选了什么、帮助的先后顺序（`events.story`）。
- 旧的游戏接口遇到新系统的题号（`ti_` 开头）一律拒绝，包括记录成绩、下一题、错题本和旧的答题记录。所以新系统的题不会被算进课程的成绩、掌握度、XP 或误解证据。
- 暂时用固定脚本出题：实验室尾插那一空 → 尾插填空 → 头插找错 → 尾插排序 → 尾删迁移题。同一步答错两次，会问要不要提示。由规则或模型决定下一步，要到 TA5。
- 课程旧数据的只读转换（`legacy.py`），给 TA2 用：
  - 每道题一条，附上错题本里的选择（同一个选择报了两次只算一次）和误解记录。
  - 旧数据里帮助看没看过一律记"不知道"，旧的"通过"不会被当成独立完成。
- `clear_user_data.py` 改成可以测试的函数，也会清掉新系统的记录。

**怎么验证的**：
- 新测试 63 个：
  - `test_teaching_grading.py`：每种题、12 个操作逐个答对和答错；排序题的每个合法顺序都算对；找错题先找行再修复；页面拿到的数据里没有答案。
  - `test_teaching_events.py`：重发 10 次只记一次；同一版本两个操作只成功一个；旧页面 409；伪造字段、伪造选项、别人的计划或题目都不写入；完整走一遍计划，没有任何响应带答案；能用记录还原帮助顺序；提前准备的题不算见过；课程的表一行不变；旧接口拒绝新题号。
  - `test_clear_user_data.py`。
- `backend/teaching_pg_check.py` 在一个临时 Postgres 数据库上检查 SQLite 测不到的东西，12 项全过：
  - 从空库迁移到最新，退一步，再升级。
  - 10 个线程同时发同一个请求，只记一次。
  - 10 个不同操作同时落在同一版本上，只成功一个。
  - 5 个页面同时开第一个计划，只建一个。
  - 答题和确认交错进行时，序号连续、不重复。
  - 写这个检查时发现并修了一个问题：两个页面同时确认同一道题已显示，可能会记两次。
- 后端全部测试：1249 通过，1 跳过。

**另外发现**（以前就有的问题，这次没改）：实验室自己的选项编号直接写着意思。比如修复题正确选项的编号是 `preserve`，排序题的干扰行叫 `decoy`，学生打开浏览器的开发者工具就能看出答案。新系统给每个实例换成了随机编号。旧实验室没动，因为改它要升实验室版本并重新冻结。

**还剩什么**：
- 学生界面还没做（TA6），现在只能通过测试和接口使用。
- 下一步是 TA2：技能和题族的划分、证据分类、学生状态（同样的记录要重算出同样的状态）。

## 2026-12-22 · Tutor Agent TA0：把现有教学行为固定成基线

**决定**：按 `docs/tutor-agent/engineering/tutor-agent-development-zh.md` 把 TA0–TA7 全部做完，然后直接找真人测试。我建议先做一个离线小实验（手写学生档案，看模型的决定好不好），你决定不做：小实验也只是模拟，优先尽快推进到真人测试。

**做了什么**（TA0，只加测试和说明，没有改应用的行为）：
- 新测试 `backend/tests/test_teaching_baseline.py`，每次跑测试都会检查三样东西：
  - 演示页的 5 个模拟学生，加上 12 个新写的分支脚本，在实验室里一步步走到总结页。每一步的决定和最后的总结都与记录一致，跑两次结果相同。分支覆盖同一个错答的四种走向、选 head、"我自己改"、拒绝后又求助、帮助后又错、迁移题错、离开后重选、重新开始。
  - Game Master 给四个固定学生的出题顺序。其中一个每题都错一点的学生，一直停在填空题，每 4 题被换到另一个操作一次，正是之前讨论的"掌握不好就一直 fill blank"。
  - 起点版本（`9174e08`，迁移头 `96f7ad4f9f4a`，实验室 `p3-demo-2026-12-21.1`）确实是已冻结的版本。
- 演示页的 5 个学生从 `ControllerStudio.jsx` 挪到 `frontend/src/components/controllerStudioProfiles.json`，演示页和测试读同一份。以前要求改实验室后手动把 5 个学生点到总结页，现在由测试代劳（CLAUDE.md 已改）。
- 本机文档 `docs/tutor-agent/engineering/tutor-agent-ta0-baseline-zh.md`：第一条路径上每道题能证明什么、不能证明什么（tail、Q1、Q2、repair、unlink 等）；现有数据哪些由前端声明、哪些由服务器核实、哪些根本没记录；术语表；开关之间的关系。

**发现**：
- 主游戏判分在浏览器里，答案键在前端数据中。
- 动画提示有没有打开、最后提示卡有没有展开，服务器都没有记录。
- 所以现有数据无法区分"独立做对"和"看完动画再做对"。新系统必须由服务器判分，并记录每次帮助的实际展示。

**还剩什么**：
- 预期结果文件 `lab_expected.json` 里每个脚本的 `reviewed` 字段都是空的，等老师确认"这就是想要的教法"。
- 题目的技能和题族划分是草稿，等老师审核。
- 下一步：TA1，服务器判题和事实记录。

## 2026-12-21 · Tutor Agent 设计与分阶段重构方案

新增本机文档 `docs/tutor-agent/engineering/tutor-agent-development-zh.md`。按当前课程、Adaptive Lab 和聊天 Tutor 的代码梳理复用边界，说明每类题能证明什么、如何保存跨天学习经历、如何用独立答题和迁移证据核实掌握。保留 Game Master 供对照和服务故障时接管。

方案分 TA0–TA7 八步，列出每一步的修改点、验证方法和回退办法。先做尾插错答到尾删迁移的完整路径。现有离线基线为后端 1,182 通过、1 跳过，前端 251 通过。此次只写文档，尚未实施新 Agent。掌握门槛、题族覆盖与研究授权还需教师和项目组确认。

## 2026-12-21 · 复查 Codex 的修改：修好第二次答错的 tutor 推送，"看到提示后改对"算帮助

**做了什么**：逐条复查了下面那条（Codex 做的）修改，大部分是对的：
- tutor 讲上一次答案的问题确实存在，修法对；
- 两道预测题换成新链表、遮住要预测的箭头，修法对；原来的图会把 32 放进"不在链表里"那一行，等于直接告诉学生答案；
- 头插的"修复"题进了总结；
- 选"我自己改"后不再显示提示；
- 看过帮助后重选同一题，不会再算成独立完成；
- 老师端只给管理员看，研究和试点期间关闭，五个模拟学生都能走到结束页。

改了一处、定了一处：
- **第二次答错的 tutor 推送**：Codex 的修法里，推送正在生成时学生又答错一次，推送就被丢掉，而且这道题之后不会再推送。推送要等模型写完整段回复，通常要几秒，快速乱点的学生很容易在这几秒里再错一次，而他们正是最需要推送的学生。现在改成：又答错时取消旧推送，按最新的答案重新推送；每道题仍然只推送一次；推送失败或被限流就不再重试。
- **看到提示后改对，算"在帮助下完成"**（你定的）：Codex 已经这样改了，这次保留。每道练习题答错后，结果页都会显示一条提示，所以练习题答错再改对，总结写"在帮助下完成"。"自己改对"现在只出现在三种情况：场景题里两个预测都答对后改对，选了"我自己改"之后改对，以及以前做过的题再做一次。

**改在哪里**：
- `frontend/src/services/pushGate.js`（新）：判断推送什么时候开始、什么时候被替换、什么时候显示。`pushGate.test.js`（新）：4 个测试。
- `frontend/src/components/AgenticSession.jsx`：推送改用上面这个判断。
- `CLAUDE.md`：实验室一节补上 Codex 的修改（新的预测题、遮住箭头的画法、"提示算帮助"、按题记录的帮助和尝试、版本号 `p3-demo-2026-12-21.1`）、老师端（管理员的两个接口、演示页、`npm run demo:tutor`）、推送规则、目录和数据表。

**检查**：
- 前端 251 个测试通过（新增 4 个），lint 通过，主程序和演示页都能构建。
- 后端 1182 个测试通过（1 个跳过），包括冻结版本检查。
- 五个模拟学生用真实控制器各跑了一遍，都能走到结束页；演示服务只接受本机访问。
- 推送的修改没有在浏览器里实测：要真实调用模型，还要在几秒内连续答错。

**状态**：和下面 Codex 的修改合成一个 commit，推送到 `main`。

**还剩什么**：
- 演示页的五个模拟学生没有自动测试，改实验室后要手动走一遍（CLAUDE.md 里写了）。
- Codex 记下的正式试点前要处理的事仍然在：历史同意与导出范围、跨轮次归因。

## 2026-12-21 · 给老师演示链表教学决策

- 修复普通课连续答错时 Tutor 拿到上一次答案的问题。填空、找错和排序现在随提交一起传递当时的题板和代码，换题时取消旧请求。改在 `AgenticSession`、`FillBlankBoard` 和 `FindBugBoard`。
- 修复 Adaptive Lab 四处容易误导学生或教师的行为。两次追问使用新链表并遮住待预测的连接。看过帮助再选同题保留记录。头插的找错、修复分别进总结。学生选择自己改后，再次出错也不会自动弹提示。改在 `adaptive_controller.py`、`adaptive_lessons.py`、`LabBoard.jsx` 等处，保留旧策略版本。
- 本机已打开 Adaptive Lab，课堂研究和试点仍关闭。管理员可选中学生观察最近的决策。教师演示页共用学生题板和控制器，支持五种模拟学生、逐步回放、手动答题和撤销。根目录运行 `npm.cmd run demo:tutor` 可单独启动，地址为 http://127.0.0.1:8013/ 。相关代码在 `lab_inspector.py`、`lab_demo.py` 和 `ControllerStudio.jsx`。
- 用浏览器走完五种起点、拒绝帮助和重新选题，核对了师生两边的总结。详细演示步骤在本机 `docs/tutor-agent/background/adaptive-lab-demo-zh.md`。这些测试只验证系统行为，学习效果还要做真实实验。正式试点前仍需处理历史同意与导出范围、跨轮次归因。

## 2026-12-20 · 只留 main 一个分支

**做了什么**：以后直接在 `main` 上工作，不再开分支和 PR。确认所有分支的内容都已经在 `main` 里之后，删掉了：
- 本地的 `feat/tutor-harness`、`feat/memory-city`、`claude/wizardly-bhaskara-6edc97`；
- GitHub 上的 `feat/tutor-harness`、`feat/memory-city`。

**改在哪里**：`CLAUDE.md` 里 Memory City 那条规则原来写着 `feat/memory-city` 这个分支名，改成了代码所在的目录 `frontend/src/prototype/`；`.claude/skills/add-operation/SKILL.md` 里同样的一处也改了。

**状态**：和这条记录一起 commit，推送到 `main`。

## 2026-12-20 · AI Tutor Controller：P3（研究试点：冻结版本、分开记录、能从日志还原、实验室自己的同意书）

**状态**：12-06 以来的改动（tutor 开场白和提示、学生错答由代码运行、P0–P3）已合成一个 commit `0cba88b`，推送到 `origin/feat/tutor-harness`，再直接合并进 `main` 并推送（没有开 PR）。commit 前后端 1178 个测试（1 个跳过）、前端 247 个测试全部通过。`docs/` 里的文献表和设计文档只在本地，不在 commit 里。

**做了什么**：让“起点实验室”可以拿去做小规模试点，并且事后能说清楚每个学生经历了什么。实验室本身对学生的教法没有变；仍然默认关闭，课堂研究期间也关闭。

- **冻结版本**：`lab_tool.py freeze` 把当前版本记进 `app/data/adaptive/frozen.json`，记三样东西：
  - 版本号（`POLICY_VERSION`，现在是 `p3-2026-12-20`）；
  - 题库的指纹：每道题的全部内容算出的一个哈希；
  - 规则的指纹：把所有入口答题路径、11 条教学路径、每种模式 300 个随机学生都跑一遍，记下系统每一步怎么做，再算一个哈希。
  - 改了任何一句提示、一道题或一条规则，指纹就变了：测试 `test_the_lab_is_the_frozen_version` 会失败，直到换一个版本号重新冻结。同一个版本号不能冻结两种内容。
  - 开了试点（`ADAPTIVE_LAB_PILOT=true`）时，如果当前代码不是冻结过的版本，服务器拒绝启动。
- **每一步记下“为什么”和“学生看到了什么”**：除了原来的题目、选项和对错，每条事件还记：
  - 这一步的用途：入口小任务 / 练习 / 预测问题 / 小练习 / 迁移题 / 帮助 / 翻页。预测问题和迁移题都不算练习。
  - 系统的决定：做了什么动作（问、演示、让学生再试……）、按哪条规则（共 43 条，每条有一句白话说明），以及这条规则当时看了哪些情况（错了几次、问过几个问题、是否拒绝过帮助……）。
  - 学生接着看到的页面：哪一页、有哪些按钮、哪句提示、结果。
  - 上一页停留了多久（毫秒）。
  - 学生在一个新版本下的第一步，还存下当时的完整状态。这样版本中途换了，也能接着还原。
- **从日志还原**：`lab_tool.py check` 用现在的代码把每个学生记下的每一步重新走一遍，逐项对比，最后再和数据库里存的状态比。另外可以把日志整理成三张表：练习、测验（迁移题）、教学片段。每个片段写清：
  - 因为什么开始（选了 curr 还是 head）；
  - 依次做了什么（动作:规则）、问了哪些问题、学生怎么答、看了哪段演示、看了多久；
  - 是否拒绝帮助、最后怎么完成的、紧接着的迁移题是否第一次就做对。
- **影子模式**（`ADAPTIVE_LAB_TEACH=shadow`）：在场景题上选错、或迁移题做错时，学生只看到普通的结果页（重试 / 看例子），系统在日志里记下“如果开着教学，这里会做什么”。这对应设计文档第 13 节的“先记录、不改学生界面，核对后再启用”。默认 `on`，照常教学；写错的值会让服务器拒绝启动。
- **实验室自己的同意书**（按你的选择）：
  - 开了试点后，学生第一次进实验室先看同意书（`app/data/adaptive/consent.json`，现在是草稿，页面上标着“草稿，尚未批准”）。
  - 不同意也照常用实验室，只是永远不会被导出。改了同意书的版本号，所有人会被重新问一次。
  - 和课堂研究的同意书是两份，互不影响。
- **导出**：`lab_tool.py export <目录>` 只导出同意且没退出的学生。
  - 学生用化名：账号 id 加 `lab:` 前缀算 HMAC，和课堂研究的化名永远对不上。不导出 id、邮箱或聊天内容。
  - 共 7 张表加一个说明文件，其中 `episodes.csv` 是分析教学片段用的表。
  - `lab_tool.py withdraw <邮箱>` 让一个学生退出以后的所有导出。
- **不分组**（按你的选择）：这一轮没有对照组，等和教授商量后再加。

**为什么**：设计文档第 13 节 P3 的要求是“冻结题库与策略版本，分开记录练习和测验，能从日志重建触发依据、实际呈现、修正和后续独立表现”，再加上第 12 节的数据约定和“先记录推荐、核对后再启用”的上线顺序。如果试点中途有人改了一句提示，数据就分不清是哪个版本教的；冻结和拒绝启动就是为了防这个。

**改在哪里**：
- `backend/app/services/adaptive_research.py`（新）：冻结、指纹、还原、整理成表、同意书。
- `backend/app/services/adaptive_controller.py`：每一步的决定和规则（`ACTS`、`RULES`）、用途、页面摘要、影子模式；版本号改为 `p3-2026-12-20`。
- `backend/app/services/adaptive_lessons.py`：题库指纹。
- `backend/app/models/adaptive.py` + 迁移 `96f7ad4f9f4a`：实验室状态表加 4 列（同意书版本、是否同意、同意时间、退出时间），事件表加 6 列（题库指纹、用途、决定、页面摘要、停留时间、起始状态）。都可以为空，旧数据不受影响。本机数据库已升级。
- `backend/app/routes/adaptive.py`：同意书接口；没回答同意书之前不能答题（409）；记录上面这些新字段。
- `backend/app/config.py`：`ADAPTIVE_LAB_TEACH`、`ADAPTIVE_LAB_PILOT`。
- `backend/main.py` 和 `backend/app/main.py`：启动时检查是否冻结。
- `backend/lab_tool.py`（新）：freeze / status / check / withdraw / export。
- `backend/app/data/adaptive/consent.json`（新，草稿）、`frozen.json`（生成的）。
- `frontend/src/components/AdaptiveLab.jsx`：同意书页面；每一步把停留时间发给服务器。
- `frontend/src/components/UnitPath.jsx`：还在同意书页面的学生，卡片显示“开始”而不是“进行中”。
- `frontend/src/services/api.js`：同意书接口、停留时间。
- 测试：`backend/tests/test_adaptive_pilot.py`（新，13 个），`test_adaptive_lab.py` 跟着改了几处断言。
- `CLAUDE.md`：实验室一节、环境变量、数据表、工具表。

**检查**：
- 后端 1178 个测试通过（1 个跳过）。前端 247 个测试通过，构建通过，lint 通过。
- 冻结两次（在两个进程里）得到同一个指纹，说明指纹是确定的。
- 在浏览器里开着试点用临时账号走了一遍：同意书 → 入口四题 → 推荐的练习 → 场景题选 curr → 问题 1 答 69 → 创建演示 → 改箭头 → 回到原题做对 → 迁移题第一次做对 → 结束页（“尾插：在帮助下完成”，“删除尾节点：独立完成，第一次就对”）。
- 对真实数据库跑 `lab_tool.py`：
  - status：1 人同意，14 步，都在 p3 版本下，冻结检查通过；
  - check：1 个学生完全还原；
  - export：教学片段那一行写的是“因为选了 curr → 问 Q1，答 69 → 推测是‘以为创建就会连上’ → 创建演示，看了约 4.9 秒 → 改箭头 → 做对，算‘在帮助下完成’ → 之后的迁移题第一次就对”。
- 导出目录和临时账号都已删除，服务器已停止。
- 没有跑 tutor-sim 或 opener matrix：这次没有改 tutor。

**过程中发现并修好的问题**：
- 第一版规则指纹只跑了入口和随机学生，有 6 条较深的教学规则从来走不到，改了它们指纹也不会变。加上 11 条固定的教学路径后，43 条规则都能走到（有测试保证），然后重新冻结。
- 启动检查原来只放在 `app/main.py` 里，而 uvicorn 实际用的是 `backend/main.py`。现在两个入口都调用同一个函数。
- 新的试点学生在课程页上的卡片写着“进行中”，其实他只是还没回答同意书。
- 指纹函数用的是导入时算的题库指纹，改了题以后不会重新计算。现在每次都重新算。

**还剩什么**：
- 同意书是草稿，要等伦理审批（IRB）批准的文字替换。
- 对照组要等和教授商量后再加。
- 入口推荐本身（推荐哪道第一题）还没有影子模式；现在的影子模式只覆盖教学片段和迁移题。
- 教学片段仍然只在实验室里，没有进主游戏。
- `adaptive_help.clarify`（用模型分类学生的提问）仍没接上：试点里系统的行为不应该依赖模型。
- 已 commit（0cba88b）并推送，已合并进 `main`。

## 2026-12-20 · AI Tutor Controller：P2（尾插的两问、单步演示、回到原题、尾删迁移）

**做了什么**：在“起点实验室”（P1 做的那个入口页面，仍然默认关闭、研究期间关闭）里加上设计文档第 6–8 节的教学环节。学生做完推荐的第一题后，按路线做一两道练习，然后都汇合到同一个场景：在 16 → 41 → 65 后面接上 69，要填的是第 4 行 `___ = newNode;`。

- **选错 `curr` 时**：系统不直接说答案，先问一个关于代码运行结果的问题（只运行到创建 69 为止，65 的箭头指向哪里？）。
  - 答 69：说明学生以为“创建”就会连上，于是演示创建这一步。
  - 答 NULL：再问第二个问题（运行你那一行之后呢？）。答 69 说明学生以为“移动 curr”就会连上，于是演示移动；还答 NULL 说明两步都推对了，直接回去重写。
  - 答“不确定”：先换成只有一个节点的小链表做一遍。
- **选错 `head` 时**：演示移动 head 会怎样（16、41、65 不再能从 head 走到）。
- **演示之后**：学生在图上自己改一条箭头，然后回到**自己的那道填空**，页面上显示之前选过的答案。
- **改完还是错**：先让学生找出“这条箭头在代码里怎么写”，再展示完整的程序。
- **限制和选择**：每一轮最多问两个问题，重试也不会多问。回答这些问题不算做错题。学生随时可以点“我自己改”，之后不再自动弹出帮助，直到他自己点“给我看一步”。
- **迁移题**：换一道新题（删除尾节点：剪断一条箭头），没有提示也没有帮助。做错了先看一个别的链表上的例子，再做一个新的链表，新链表里有两个 65，要按节点编号（65 B / 65 C）选对是哪一个。
- **结束页**：分开写每一题是怎么完成的（第一次就对 / 自己改对 / 在帮助下完成 / 看过例子后在新题上做对 / 没做完），练习和迁移题分两块写，不合成一个分数。有帮助的成功不会写成“独立完成”。
- 所有判断仍然是代码，不调用模型；也不碰掌握度、做题记录、经验值、误解记录或研究数据。每个事件都记下这一轮的情况：问了几个问题、学生的推测、是否拒绝帮助、给了哪些帮助、接下来系统做了什么。规则版本是 `p2-2026-12-20`。

**为什么**：设计文档第 13 节 P2 的范围和验收标准：
- 选 curr 后答 69 / 先 NULL 后 69 / 两次 NULL，分别进入创建演示 / 移动演示 / 直接重试，每条路径最多两问。
- 允许退出，拒绝后不再自动弹窗，辅助下的成功不算独立掌握。
- 创建语句提前的合法顺序要认可；两个同值节点能按编号分别选中。
- 重发同一次提交不重复算错，也不跳回旧题；研究期间不显示任何教学动作（实验室在研究期间整体关闭）。

**改在哪里**：
- `backend/app/services/adaptive_controller.py`：教学环节、计划、结束页小结。
- `backend/app/services/adaptive_lessons.py`：
  - 新增三道小题：一个节点的小链表、给箭头起代码名、两个 65 的新链表；
  - 同值节点在选项里带上编号；
  - 修改“在图上改箭头”这道题的题干：原来写的是“从 16 出发最后到 69”，连 41 → 69 也算满足，现在写明要依次经过 16、41、65、69。
- `frontend/src/components/AdaptiveLab.jsx`：新增问题、小练习、结束页三种页面，加上“我自己改”和“给我看一步”两个按钮，显示提示语和之前选过的答案。
- `frontend/src/components/LabBoard.jsx`：
  - 同值节点显示编号；
  - 不在链表里的节点按链画在一起（移动 head 之后，16 → 41 → 65 作为一条链显示）。
- `backend/tests/test_adaptive_lab.py`：新增 27 个测试，包括：
  - 三条验收路径；
  - 400 个随机学生都不会被问超过两次；
  - 每条路线都能走到场景题和迁移题；
  - 用实际运行代码核对每道新题的答案和每段演示的说明。比较时按节点而不是按数值：在 30 → 65 → 65 上，保留了错的那个 65 的箭头，读起来也是“30, 65”，必须判错；
  - 重发提交和旧页面提交。
- `CLAUDE.md`：实验室一节。

**检查**：
- 后端 1165 个测试通过（1 个跳过）。前端 247 个测试通过，构建通过，lint 通过。
- 在浏览器里用临时账号走了一遍：选 curr → 两个问题 → 移动演示 → 改箭头 → 回到原题做对 → 迁移题做错 → 例子 → 两个 65 的新题选对 → 结束页；又走了选 head → 拒绝帮助 → 再错 → 给我看一步。
  - 事件 28 条；掌握度和经验值都还是 0。
  - 临时账号已删除，服务器已停止。
- 浏览器里发现并已修好：
  - 答错后“下一题”按钮写的是当前这道题的名字，实际会跳到迁移题；
  - 问题 1 把第 3 行标成“下一步运行”，但图上第 3 行已经运行过了；
  - 演示里的行标改成“这一步”；
  - 窄面板里链尾的 NULL 被截掉。

**还剩什么**：
- 这个教学环节只在实验室里，没有进主游戏（AgenticSession）的题目，那是之后的工作。
- 设计文档的 P3（研究试点）还没做；`adaptive_help.clarify`（用模型分类学生提问）仍没接上。
- 最好先请教授或老师看一遍提示语和演示的说明。
- 已 commit（0cba88b）并推送，已合并进 `main`。

## 2026-12-20 · AI Tutor Controller：P0（让学生看到的事实都对）和 P1（入口小任务 + 推荐第一题）

**为什么**：GPT 写的设计文档 `docs/tutor-agent/background/ai-tutor-controller-zh.md`（只在本地）做了一次模拟评估，提出“AI Tutor Controller”方向，分 P0–P3 四步。你看过后决定先做 P0 和 P1。P0 的验收标准：第一个空的重放里没有编造的错答；新建的节点在接上之前不显示成已经接上；“程序停没停”和“结果里有没有环”分开说。P1 的验收标准：每条分支都能用固定操作重放；跳过、中途离开再回来、换一道推荐题，都不改变原来的进度。

**另一个工具留下的半成品（之前没记录，这次一起检查）**：在我开始之前，工作区里已经有另一个工具做了一半的改动，没写进这个记录。它做了这些：
- 填空题板的“当前状态”图重写（`frontend/src/services/fillBlankSteps.js`、新的 `ExecutionSnapshot.jsx`）：每个节点有固定编号，新建、断开、释放分成三步显示。
- tutor 在学生做题时不再拿到标准答案（`tutor_agent._analysis`），`routes/tutor.py` 只认学生真正选的那个错答。
- 一个“入口实验室”的后端雏形（`adaptive_lessons.py`、`adaptive_boards.py`、`routes/adaptive.py`、数据表、开关）。这部分还缺控制器文件，**后端因此启动不了**，开关也默认打开，违反“新功能默认关”的规矩。

我逐项检查后，保留了它方向正确的部分，修掉了问题，补上了缺的部分（见下）。

**P0 做了什么（全部有测试）**
- **开着的空不算错**：以前学生还没动第一个空，tutor 就收到“第 2 步出错”或“顺序错了”（12 种操作的开局全部如此）。现在 tutor 收到的是“第 N 步是当前要填的空”，只有学生真选错了才说“他选了 X”，而且 X 是他真选的词，不会是占位符 `___`。新测试 `backend/tests/test_fill_replay.py` 用 12 种操作、3 档难度的真实题目重放：开局全部没有错误标签，第一个空的每个错误选项都对得上学生真选的词。
- **“运行学生答案”只跑他写的部分**：浏览器发来的程序里，后面那些还没填的空是用标准答案补上的，那不是学生写的。另一个工具的做法是只跑到他选的那一行就停，但这样会漏掉他这个选择在下一行（题目自带的行）造成的崩溃。例子：尾插第一空选 `curr = NULL`，下一行的循环会崩溃。现在改成跑到下一个还开着的空之前为止。题目自带的行照常跑，所以他造成的崩溃会被说出来；补上的标准答案不跑，也不说最终结果。
- **递归里出错，说对是哪一步**：sortList 的错答会无限递归。以前的说法是“第 3 步（while 循环）永不停止”，把锅甩给了学生没写的那一行。现在说的是学生那一步，并注明是在它发起的递归调用里出的错（`pseudo_exec` 加了 `nested`）。
- **“程序停了”和“链表有环”分开说**：reverseList 选 `prev = head` 的情况，现在写的是：程序自己停了，但留下的链表有环，沿着 next 走永远到不了 NULL。以前 AI 曾说“循环永远不结束”。
- **新建节点不显示成已接上**：另一个工具重写的题板，我加了一个对照检查：后端执行器把正确程序在 8 种操作的所有测试链表上逐行运行，导出每一步的真实内存状态（`backend/export_step_fixtures.py` → `frontend/src/services/fillBlankSteps.fixtures.json`）；前端题板的每一步都要和它逐节点、逐指针一致（`fillBlankSteps.test.js`，44 块板，全部一致）。改了这 8 种操作的模板就要重新导出，否则 `test_step_fixtures.py` 会失败。
- **找错题“找行”阶段的泄露（这次测出来、这次修好）**：另一个工具缩短了“找行”提示，丢了一句原则：“不要说每一行应该做什么”（一说就暴露了哪一行没做到）。结果学生点了一行正确的代码后，5 次里 5 次 tutor 把他引向真正的错行，其中 1 次直接念出了那一行。我把这句原则放回去后，重跑 6 次，0 次指向错行，都是带他从第一行开始在自己的链表上一步步走。
- **tutor-sim 19/19 通过**（其中判断学生说法对错的两个场景，在 tutor 拿不到标准答案的情况下也通过）。`TUTOR_VERSION` 现在是 `2026-12-20.2`。

**P1 做了什么：入口实验室（默认关）**
- 开关是 `ADAPTIVE_LAB_ENABLED`，默认关；只要课堂研究开着（`STUDY_ENABLED`）就自动关，不管开关怎么设，免得两组学生看到的东西不一样。
- 打开后，学习路径（Stress-Free）顶上会出现一张卡片“从你会的地方开始”，有三个按钮：帮我选起点、先看基础演示、自己选练习。选起点后做 2 或 4 个图上小任务（D1–D4，加一道复核题 D1a/D2a/D3a）：点节点或 NULL，确认后才提交。“不确定”也算一个回答，中途可以结束。做完之前不讲对错。
- 做完给**一道**推荐的第一题，理由只复述学生自己做过的动作，例如“你说执行 p = q 之后 5 的箭头指向 2”。不给分数、百分比或误解标签。可以直接开始，也可以先看例子、换难一点的、换简单一点的。试做一次由服务器判对错；做错了给一句提示，可以再试、看例子或换一道。
- 分流规则就是设计文档第 4 节那张表，写成纯函数（`backend/app/services/adaptive_controller.py`）。题目和答案都在服务器（`adaptive_lessons.py`），网页永远拿不到答案。整个过程不调用模型。
- **自己的数据，绝不碰课程数据**：两张新表 `adaptive_practice`（每个学生的当前位置）和 `adaptive_events`（每一步操作、技能 K1–K4、服务器判的结果、试做细节），迁移是 `09b9059052ca`，本地库已升级。它从不读写掌握度、答题记录、经验值、误解记录和研究数据。同一个操作重发只算一次，旧页面发来的操作会被拒绝。
- 前端：`AdaptiveLab.jsx`、`LabBoard.jsx`（可点选节点、可以改一条箭头的图）、`UnitPath.jsx` 的入口卡片、`App.jsx`。
- 测试 `backend/tests/test_adaptive_lab.py`（23 个）：
  - 7 道入口题“对 / 错 / 不确定”的全部 2,187 种组合，和另外独立写出的文档表格逐一对照；
  - 文档里的验收脚本；
  - 每道题的标准答案都用执行器真跑代码核对过；
  - 关闭和研究期间打不开；
  - 一整轮“跳过 → 开始 → 离开再回来 → 换难的 → 换简单的 → 重做 → 从头开始”之后，课程相关的每张表逐行不变。
- 浏览器实测：用临时账号在本机点完一整轮，含选点、画箭头、排代码、看例子、离开再回来。截图都正常；数据库里只多了实验室自己的 14 条事件，掌握度、答题记录、经验值都是 0。测完删掉了临时账号。

**检查结果**：后端 1138 个测试通过（1 个跳过），前端 247 个通过，前端构建成功。新文件没有 lint 问题；`App.jsx` 里有一条 lint 报错是以前研究代码就有的，不是这次带来的。

**还剩什么**
- P2（尾插的两问诊断、单步演示、回到原题、迁移到尾删）还没做。题库里已经有这部分的题（Q1/Q2、演示、unlink），暂时没用上。
- 另一个工具写的 `adaptive_help.py`（用模型给学生的提问分类）没有接上，留给 P2/P3。
- 现在的试做在实验室里进行，不进主游戏。设计文档设想的“由服务器签发一次主游戏试做资格”要改 `game_master`，等 P2 再定。
- 这次的 tutor 改动没有重跑整张 opener 表（约 144 次模型调用）。`opener_matrix.py` 的“游戏运行了什么”那一列，现在和路由用的是同一个函数。
- 实验室界面文字是英文，设计文档里的中文是示例。给学生开之前，请老师看一遍入口题和推荐理由。
- 研究问题要不要因为这个方向改动，需要和教授谈；在那之前，实验室在课堂研究期间一直是关的。

---

## 2026-12-20 · 学生的错答由代码真正运行一遍，结果作为事实交给每个学生的 AI

**为什么做**：
- 上一条改完后，AI 一打开就会解释学生的错答在题板上做了什么。但它是自己推算的，有时推错：
  - removeAtPosition 排序题：AI 说 "99 被释放"，实际不是。
  - reverseList 填空选 `head`：AI 说 "92 和 87 被切掉"，实际是 62 指向自己、链表绕圈。
- tutor 讲错学生的错误，比不讲还糟。用户选了方案 A，原话："肯定不能有错误，这样的影响太大了"。
- 以前只有实验组的 tutor 在 `[MISCONCEPTION EVIDENCE]` 里拿到"运行结果"，而且只覆盖打了误解标签的选项。对照组的 AI 只能自己推，会讲错。

**改了什么**：
- **题板把错答拼成完整程序发给服务器**（`tutorOpener.js` 每个状态多了 `run`）：
  - 填空：这一空用学生选的，其他空用正确答案。
  - find bug：找到 bug 行后选错的修法，放进那一行。找行阶段不发，因为逐步运行会显示哪里出错，而找出这一行正是这道题。
  - 排序：整个顺序提交并且失败时，按学生放的顺序发。
- **服务器运行它**（新文件 `backend/app/services/answer_run.py`，用的是出题检查用的同一个执行器 `pseudo_exec`）：
  - 每一步之后，每个指针指向哪个节点，每个节点连到哪里。
  - 崩溃时，崩在第几步、原因是什么。
  - 最后结果和目标比，内存泄漏、已释放的节点还连在链表里，都写出来。
  - 交给 AI 的标记是 `[WHAT THEIR ANSWER DOES]`，第一轮和之后每一轮都给。每个学生都给，两组一样。
- **碰巧在这块题板上算对的错答**也说清楚。例子：sortList 把头两步对调，只有空链表才出错。这时告诉 AI"这块题板上结果是对的"，再给出游戏测试用的最小出错链表，AI 才能讲清为什么游戏不收。
- **实验组的误解证据去掉了"运行结果"**（`misconception_model.tutor_note`）：两组现在只差误解信念和它出现过几次。
- **执行器小改**（`pseudo_exec.py`）：记录崩在哪一行、链表绕回哪个节点，`run(trace=True)` 时记录每一步。原来的判题结果不受影响，有测试锁住。
- **两处措辞，第一轮跑完后改的**：
  - 第一版标题写"游戏运行了他的答案"。7/24 的答错后第一句说成学生看见了，比如 "That's why the game stopped on step 2"、"You can see it on your board"。现在标题写明"学生没看到这次运行"，第二轮 0/24。
  - 绕圈原来写成 `62 → back to 62`，AI 读成 "62 指回 92"。现在写成 `back to 62 (62 points to itself)`。
- **出错不影响聊天**：浏览器发来的内容读不懂、太大或类型不对，就丢掉，AI 照常回答，不报错。
- **改在哪里**：
  - 后端：`answer_run.py`（新）、`pseudo_exec.py`、`routes/tutor.py`（`TutorRequest.answer_run`）、`tutor_agent.py`（`TUTOR_VERSION` 改为 `2026-12-20.1`）、`misconception_model.py`。
  - 前端：`tutorOpener.js`（新增 `boardOf` 和 `run`）、`TutorChat.jsx`、`AgenticSession.jsx`。
  - 文档：CLAUDE.md 的 "Opening turn" 一节、学习研究 "Tutor channel" 那条、目录结构；tutor-sim 的 `SKILL.md`。
- **测试**：
  - 后端：新增 `tests/test_answer_run.py`。其中一条：24 个误解、每个误解对应的每个操作、每块测试题板，AI 拿到的说法都和执行器的判定一致。另有 3 个路由测试，1 条确认实验组证据里不再有运行结果。全部 964 通过。
  - 前端：新增 4 个测试，全部 199 通过。eslint 只剩以前就有的一个警告。`vite build` 通过。
  - tutor-sim：19/19 通过。`verdict_wrong_claim` 一次失败是措辞问题：AI 说的是 "I don't think that works"，已把它加进认可的说法里，重跑 3/3 通过。
  - `opener_matrix.py` 现在也发 `answer_run`；Questions 表最后一列是"游戏运行出的结果"，可以对着它检查 AI 说的对不对。

**结果**（36 道题，每轮 144 次调用，和上一条第二轮比）：
- 文件：
  - 定稿：`docs/tutor-agent/evaluation/replies/2026-12-20/tutor-replies-2026-12-20-runs-answer.xlsx`/`.json`。
  - 第一版措辞：`docs/tutor-agent/evaluation/replies/2026-12-20/tutor-replies-2026-12-20-runs-answer-v1.xlsx`/`.json`。
  - 绕圈写法改后的复查：`docs/tutor-agent/evaluation/replies/2026-12-20/tutor-replies-2026-12-20-loop-check/`，insertAtHead 和 reverseList 填空，各跑 3 次。
- **逐条对照执行器**（答错后的第一句，填空 12 + 排序 12）：
  - 关于代码的事实全部对上。
  - 上一轮错的两处，removeAtPosition 排序和 reverseList 填空，现在都对了。
  - 定稿里只剩一句半错：reverseList 说 "62 ends up pointing back at 92"。改了绕圈写法后复查 3 次，都正确地说成指向自己。
- **说成学生看见了运行**：答错后第一句 7/24 → 0/24；"I need more guidance" 的回复里还有 1 处（sortList，"when the game tries to do that"，是假设语气）。复查里 6 句有 1 句 "Your board shows this"。
- 其他计数和上一轮差不多：
  - 反问 0。
  - 答错后第一句讲到学生选的东西：fill blank 12/12，find bug 11/12。
  - 答案代码 0。
  - "以前犯过" 计数为 2/24，实际都是误报，匹配到的是 "come from before the next line"。
  - 视频 2/144。
- find bug 答错后的第一句不变：它是在找行阶段，本来就不发运行结果。

**还剩什么**：
- **接近说出答案的地方和上一轮同类，需要教授判断**：
  - insertIntoEmpty 排序只有两步，解释为什么错就等于说出顺序。
  - reverseList 的追问里有 "31 is the last node, so it should point to nothing"。
  - removeAtHead 填空说 "the step before the move has to leave something pointing at 51"。
- **研究影响**：两组差别变小了，只差误解信念和复发次数。论文里要这样写"tutor 知道误解"的含义，也影响第二篇的样本量估计。
- 没有在浏览器里实际点过一遍。
- 已 commit（0cba88b）并推送，已合并进 `main`。

**为什么做**：12-06 改过的固定开场白给教授看后，教授还是不满意。
- 学生正是因为不会才打开 tutor。固定文字只是反问，比如 "What are you thinking for this blank?"、"You tried 'head' there. What did you expect it to do?"，学生只会更懊恼。
- 真正的解释要等学生再打 "I need more guidance" 才出来，太晚了。
- 教授要的是：一打开就由 AI 给 guidance。没作答时讲这一步要做什么；答错后讲选的东西错在哪里；然后问一个苏格拉底式问题。还是不能给答案。

**改了什么**：
- **打开 tutor 就调用 AI**：
  - 浏览器把"刚才发生了什么"告诉 AI，比如"学生在这一空答错后打开了 tutor"。
  - 服务器给 AI 的要求（`tutor_agent._OPENING_NOTE`，标记 `[OPENING TURN]`）：
    - 先帮忙，不要一开口就反问学生怎么想。
    - 答错了：讲他选的值、行或顺序放到题板的链表上实际会怎样，为什么不对。
    - 没作答：讲这部分代码要达到什么、难在哪里，但不讲用哪些步骤达到。
    - 然后只问一个看题板就能回答的问题。
  - 这句会存进对话。关掉再打开，题板没变就直接显示原来的对话；题板变了（新的错、下一空、换了顺序）就再请 AI 说一句。
  - 第二次答错时自动弹出的那条也走同一条路。
  - 固定文字只在 AI 连不上或被限流时兜底。
- **AI 现在能看到题板上的链表**：Current state、Goal state、要插入的值、index。以前它从来没看到过具体数值，没法说"在你的链表上会怎样"。
- **两处措辞**：
  - 题板提示传给 AI 时，从"这一步的教学要点"改成"留给学生回答的问题，引导他、别替他答"。第一轮 detectCycle 把提示的答案直接说了出来。
  - find bug 找行的时候，AI 不讲每一行应该做什么，因为那等于告诉学生哪一行没做到。
- **改在哪里**：
  - 前端：`frontend/src/services/tutorOpener.js`（新增 `boardPicture`、`openingKey`、`openingMessage`、`stuckMessage`）、`TutorChat.jsx`、`AgenticSession.jsx`。
  - 后端：`tutor_agent.py`，`TUTOR_VERSION` 改为 `2026-12-20`。
  - 文档：CLAUDE.md 的 "Opening turn" 一节。
- **测试**：
  - 后端：新增 5 个测试，全部 901 个通过。
  - 前端：新增 3 个测试，全部 195 个通过。
  - tutor-sim：新增 3 个开场情景，19/19 通过。
- **测试脚本** `opener_matrix.py`：(1)(2) 现在是 AI 回复；(3a)(3b) 是同一段对话里的第二句。全跑一次约 144 次调用。

**跑了两轮**（36 道题，每轮 144 次调用，每条只跑一次）：
- 第一轮存为 `docs/tutor-agent/evaluation/replies/2026-12-20/tutor-replies-2026-12-20-v1.xlsx`/`.json`，发现三种问题：
  - find bug 有 5/12 先讲"每一行该做什么"，再把学生引到 bug 那一行。
  - detectCycle 把提示的答案说了出来。
  - insertIntoEmpty 排序题说出了两步的顺序。
- 按上面"两处措辞"修改后跑第二轮：`docs/tutor-agent/evaluation/replies/2026-12-20/tutor-replies-2026-12-20.xlsx`/`.json`。

**第二轮结果**（和 12-06 改后那轮比）：
- 第一句话反问学生（"what are you thinking / what did you expect"）：fill blank 12/24 → 0/24。
- 答错后的第一句讲到了学生选的东西：fill blank 和 find bug 都是 12/12。以前固定文字只是复述一遍，现在是解释。
- find bug 和 ordering 的第一句：以前 12 个操作是同一句话，现在每个操作都不同。
- 第一句的长度中位数：从 24–46 词变成 84–136 词。问号中位数仍是 1。
- 第一句以问题结尾：没作答时 31/36，答错后 34/36。
- 文字里出现答案代码：0。说成"以前犯过"：0。从"链表是什么"讲起：1/144。视频：1/144（reverseList find bug，学生说 "I need more guidance" 时 AI 自己发的）。

**还剩什么**：
- **仍有接近说出答案的地方**，需要教授判断能不能接受：
  - fill blank：reverseList 答错后说 "prev should start out with nothing in it"（就是 NULL）；detectCycle 三处都在暗示"两个指针从同一个地方出发"；mergeSortedLists 答错后说 "It's a placeholder node"；insertIntoEmpty 说"要先做出这个节点"。最后这种程度教授之前接受过（"this first step is only about making the box"）。
  - find bug：AI 讲"这段代码难在哪里"时，讲的常常就是 bug 本身（sortList "两半要各自以 NULL 结尾"，detectCycle "它有没有发现两个指针相遇了？"）。没有指出是哪一行。
  - ordering：insertIntoEmpty 只有两步，讲道理就等于讲顺序（"make the node first, then connect head to it"）。
- **AI 偶尔把代码的执行结果讲错**：第一轮 reverseList 说 92、87 被切断（实际是 62 指向自己），第二轮 removeAtPosition 说会释放 99（实际是 4 或者直接报错）。两轮共 144 条开场里发现 2 处。
  - 可以改成用代码实际运行学生的答案，把结果告诉 AI。但这正是实验组 `[MISCONCEPTION EVIDENCE]` 里"在题板上跑出来的结果"那一部分，所有学生都给的话，两组的差别只剩"误解的说法和以前出现的次数"。要先和教授商量实验设计。
- **没测到的**：浏览器里实际打开的样子（加载时的等待点、关掉再打开）、多轮对话、tutor 开着时答错。
- **研究数据**：`student_unit.csv` 的 `tutor_turns` 现在包括 AI 开场，学生没打字也算一次。`tutor_turns.csv` 里 `proactive=1` 的就是开场，可以分开算。

**文件**：`docs/tutor-agent/evaluation/replies/2026-12-20/tutor-replies-2026-12-20.xlsx` 和 `-v1.xlsx`（只在本地）。看 "Before vs after" 和 "Summary" 两张表。

---

## 2026-12-06 · 按 tutor 测试的结果改了开场白、提示和 tutor 收到的信息，重跑对比

**为什么做**：下面那条记录发现的问题。另外，用户和教授开会时也发现 fill blank 的提示 "start at the head"（空是 `curr = ___;`）直接给了答案。

**改了什么**：
- **step hint**（`static_questions.py` 的 TEMPLATES）：46 条里改了 33 条。现在每条都是问句，不出现这一步空里要填的东西。
  - 用新的自动检查回头看旧提示：19 条说出了自己那一步的答案，不只是之前数的那 6 条。比如 insertAtHead 第 2 步 "point to the old head"，mergeSortedLists 的 "Why return dummy.next"。
  - 新测试在 `backend/tests/test_step_hints.py`：提示必须是问句，不能含这一步任何一组空的答案。
  - 题目池里存的旧题，每次发给学生时换上现在的提示，不用重新生成。
- **打开 tutor 的第一句话**：新文件 `frontend/src/services/tutorOpener.js`。三个题板的状态、开场白、tutor 用来判断对错的参考答案，都放在这一个文件里，题板、聊天框和测试脚本用同一份代码。有 Vitest 测试。
  - find bug 没作答：请学生拿 "Current state" 的链表手动跑代码，对照 "Goal state"，问"第 1 步做了什么？"
  - find bug 点错一行后："第 K 步没问题。跑到第 K 步为止，一切还对吗？"（用点错的那一行把代码分成两半）
  - ordering：题板现在会把状态告诉 tutor。开场白分三种：还没放、放了几步、整排错了（指出题板提示的那一步，问它需要的东西是不是已经有了）。
  - fill blank 选错后：问"你本来预期它做什么？"
  - 每句开场白都只以一个问题结尾。
- **AI 现在能看到开场白**：聊天框把开场白随第一条消息发过去，服务器放进第一轮的上下文，不存进对话记录。存进去的话会被算成 tutor 回复过一次，影响视频推送的时机。
- **find bug 的参考答案**：
  - 以前浏览器发给 tutor 的正确答案是空的，tutor 被告知"没有错误、每一行都是多余的"。现在发的是改好 bug 的代码，tutor 知道 bug 在哪一行。
  - tutor 同时被告知：找那一行就是这道题本身，不要把学生往那一行引。
  - find bug 不再自动诊断，因为诊断出来的只是 bug 的概念，也就是答案。
  - 顺带修了一处：tutor 第二次错后自己弹出时，fill blank 的参考答案是带空的代码。
- **学生历史**：这道题刚犯的错和以前题目的错分开列，不再被说成"你之前也选过"。
- **tutor 的指令**：加了三句原则：从学生在这道题的位置讲起，不从"链表是什么"讲起；一次只问一个问题；学生要更多帮助时，把下一步变得更小、更具体。`TUTOR_VERSION` 改为 `2026-12-06`。
- **测试脚本** `.claude/skills/tutor-sim/opener_matrix.py`：
  - 改成用 node 直接跑前端的代码，不再把前端逻辑翻成 Python，所以下面那条记录里"前端改了要同步改脚本"已经不需要了。
  - 新增 `--before` 参数，生成前后对比表和 Summary 表。

**重跑结果**：`docs/tutor-agent/evaluation/replies/2026-12-06/tutor-replies-2026-12-06-after.xlsx` 和 `.json`（只在本地）。36 道题、72 次调用，每条只跑一次。
- fill blank 开场白里的提示说出答案：6/12 → 0/12。
- ordering 答错前后开场白一样：12/12 → 0/12。
- AI 回复字数中位数：
  - fill blank：没作答 136 → 76，答错后 136 → 85；
  - find bug：164 → 70，160 → 66；
  - ordering：152 → 66，137 → 52。
- 每条回复里的问号中位数：2 → 1。
- 没作答时以问题结尾：fill 2 → 5，find 0 → 10，ordering 0 → 8（各 12 条）。答错后变化不大：fill 8 → 7，find 1 → 3，ordering 3 → 4，很多以"告诉我你看到了什么"结尾。
- 把这一次的错说成以前犯过的：12/36 → 0/36。
- 从"链表像一串盒子"讲起：25/72 → 0/72。
- tutor-sim 16/16 通过。视频推送单独重复跑：
  - 学生一直卡住时 5/5 发了（之前记录是 6/6）；
  - 只有开场白之后 0/3 发、第一条消息 0/3 发，这两种情况本来就不该发。
- 测试：后端 896 个、前端 192 个全部通过。

**还剩什么**：
- 少数回复仍接近说出答案：
  - fill blank：insertIntoEmpty 没作答时、mergeSortedLists 答错后（"哪个选项能新建节点？"）、detectCycle 答错后（"两个指针从同一个地方出发"）；
  - find bug：reverseList 答错后问 `prev` 的初值"对第一个节点合理吗"。
  - 这些算引导还是泄露，需要和教授一起定。
- find bug 没作答时的开场白、ordering 还没放任何一步时的开场白，12 个操作还是同一句话（只是现在给了学生一个具体动作）。
- ordering 整排错得多时，题板显示的是操作级提示（TEMPLATES 的 `hint`，例如 "Traverse to the last node before linking."），是陈述句，这次没改。
- AI 偶尔用 `**粗体**`，聊天框会原样显示星号（5/72，之前 3/72）。
- 没测：tutor 第二次错后自己弹出的情况、多轮对话、后面几个空、find bug 的选修复阶段。建议在浏览器里每种题型抽查一两道，看开场白和 Excel 是否一致。
- 已 commit（0cba88b）并推送，已合并进 `main`。

**改在哪里**：
- 后端：`backend/app/services/static_questions.py`、`tutor_agent.py`、`question_pool.py`、`backend/app/routes/tutor.py`。
- 测试：`backend/tests/test_step_hints.py`、`test_tutor_context.py`、`test_tutor_harness.py`、`test_question_pool.py`。
- 前端：`frontend/src/services/tutorOpener.js`（新）和 `tutorOpener.test.js`（新）；`FillBlankBoard.jsx`、`FindBugBoard.jsx`、`TutorChat.jsx`、`AgenticSession.jsx`。
- 文档和脚本：`CLAUDE.md`、`.claude/skills/tutor-sim/SKILL.md`、`opener_matrix.py`。

## 2026-12-06 · 记录 tutor 在每种题、每个时刻说什么（给教授看的 Excel）

**为什么做**：和教授开会试用产品，发现 find bug 一打开 tutor 就是 "Which line looks suspicious to you so far?"，对学生没有引导。教授要求把 unit 1-5 的三种题型都测一遍，记录三种情况下 tutor 的回答：没作答就打开、答错一次再打开、输入 "I need more guidance"。

**怎么测的**：新脚本 `.claude/skills/tutor-sim/opener_matrix.py`，12 个操作 × 3 种题型 = 36 道题，用了大约 72 次 Haiku 调用。
- 打开 tutor 的第一句话不是 AI 写的，是前端 `TutorChat.jsx` 的 `buildGreeting` 按题型和题板状态拼的固定文字。脚本把它和三个题板的状态逻辑翻成 Python 来算，前端改了要同步改脚本（tutor-sim 的 SKILL.md 里写了）。
- "I need more guidance" 走真实的 tutor 接口和真实模型，每次是一个全新学生、内存数据库。答错的情况下，像浏览器一样把错误写进错题本。分没作答（3a）和答错后（3b）两种。
- 结果：`docs/tutor-agent/evaluation/replies/2026-12-06/tutor-replies-2026-12-06.xlsx` 和 `.json`（只在本地）。

**发现的问题**（每条只跑了一次）：
- **打开时的固定文字**：
  - find bug 没作答时 12 道全是那句通用话；答错后 12 道是同一句"Step X 没问题，在脑子里走一遍"。
  - ordering 题板不给 tutor 任何信息，答错前后都是同一句通用话。
  - fill blank 会显示这一步的提示，但 12 个第一步提示里有 6 个是陈述句：4 个直接说出了答案（"start at the head"），2 个几乎说出了（"creation comes first"）。
- **AI 收不到开场白**：服务器只用数据库里存的对话，开场白不存。学生回答开场白的问题时，AI 不知道问的是什么。
- **AI 的回答太长**：中位数 136-165 个英文单词、4-5 段。大多数先从"链表像一串盒子"讲起，unit 4-5 也这样。一次常问 2-3 个问题，没作答时很少以一个具体问题收尾：find bug 0/12、ordering 0/12、fill blank 2/12。
- **把这一次的错误当成以前犯过的**：答错一次后的 36 条回复里有 12 条说"你之前也选过这个 / 这个顺序在你的错题本里出现过"。原因是刚写进错题本的这条错误，会作为"反复出现的错误答案"出现在 tutor 的学生历史里。
- **接近说出答案**：几条 fill blank 和 ordering 的回复差不多把答案说出来了（例如 detectCycle"两个指针从同一个地方出发"，sortList"函数第一件事应该是检查够不够拆"）。find bug 没作答时的回复大多直接把学生引向有 bug 的那一行。
- **做得好的**：答错后的回复会具体解释这次的选择为什么不行，再问一个和它有关的问题。fill blank 答错后的回复 12 条里有 8 条以问题结尾。

**还剩什么**：代码没有改。先和教授一起看 Excel 再定怎么改。可以考虑的方向：find bug 和 ordering 的开场白要用上题板信息；fill blank 的提示改成问句；把开场白存进对话；学生历史里排除当前这道题的错误；回复要短，一次只问一个问题。改完重跑这个脚本对比。

## 2026-12-05 · 论文细节表补了一行："学生做的是什么，是不是游戏"

**为什么做**：看表时发现没写这几篇论文是不是用游戏的形式。我们的项目是游戏，这是一个明显的不同。

**查到的**：6 篇（5 篇加 Gusukuma 2018）都没有用游戏，学生都是写代码：课堂 lab 作业、学习管理系统里的编程练习、作业平台、自动评分系统，Gusukuma 用的是积木式编程环境 BlockPy。全文里搜了 game、gamification、badge、leaderboard、points、XP，出现的都和学习活动无关（统计方法名 Games-Howell、"game the system"、实验的加分）。11-18 扩大检索读的 39 篇里也没有游戏类的论文，所以"游戏化学习"这方面的文献我们还没查过。

**改了什么**：新文件 `docs/RQ_literature_5_papers_2026-12-05.xlsx`（只在本地）。12-04 那个文件当时在 Excel 里开着，没法覆盖，可以删掉。
- Details 和 Design comparison 各加一行"What students did (a game or not?)"，新加 6 条原文引用（共 239 条），脚本检查全部通过。
- Design comparison 里我们的研究写明：是游戏，学生是选选项而不是写代码；两组玩的是同一个游戏，所以实验不测游戏本身有没有用。Gap check 最后一行也加了这一点。
- Read me 里说明了"没有提到游戏"是怎么查的。
- 重建命令改成输出到新文件名：`build_lit_rq.py . ../RQ_literature_5_papers_2026-12-05.xlsx`（在 `docs/rq-literature-2026-12-04/` 下运行）。

**还剩什么**：如果想把"游戏里的 AI tutor"也算进研究空白，需要另外查游戏化学习加 AI tutor 的文献。

**同一天又补了一项："做出来并测过了，还是只是提出想法"**。Overview 加了第一列，Details 和 Design comparison 各加了第一行。新加 3 条原文引用（共 242 条），检查全部通过。结论：6 篇都把系统做出来了，没有一篇只是提出想法；差别在测到了什么程度：
- 用随机分组测了学习效果：Bassner（按学生随机分组）、Tran（按 lab 班级轮换）；
- 随机分组，但只看作业里重复犯错，没有测验：Liding（Tell or Ask）；
- 在课上用过，但只有学生评分，作者自己说是初步结果：Niousha；
- 只检查了标注准不准，效果研究还在进行：Liding（误解检测）；
- 测了学习效果，但不是随机分组：Gusukuma 2018。
我们的研究：系统做好了，自动测试通过，tutor 用模拟学生测过；还没有真学生测过，没有结果。

## 2026-12-04 · 给教授的 5 篇论文细节表（英文 Excel）

**为什么做**：教授觉得上次发的 5 点总结缺少细节，看不出每篇论文研究了什么、怎么研究的、结论是什么。要拿去和教授讨论 RQ。只写上次专门看过的 5 篇，不写全部 44 篇。

**做了什么**：`docs/RQ_literature_5_papers_2026-12-04.xlsx`（只在本地），英文。旧的 `docs/literature-review.xlsx`（11-10，旧方向的 18 篇）没有动。
- 5 篇：Tran 2026、Bassner 2026、Liding 2026（Tell or Ask）、Niousha 2026、Liding 2026（误解检测）。另外加了 Gusukuma 2018（ICER，11-18 扩大检索时读过全文），只放在 Gap check 和 Design comparison 两张表里。它是目前找到的最接近的旧研究：根据误解给反馈，并且测了学习效果。
- 6 张表：Read me（目的、RQ 草稿、术语表、颜色说明）、Overview（每篇一行）、Details（5 篇并排，按问题逐行：参与者、比较什么、怎么测学习、结果数字、作者结论和局限）、Gap check（上次总结的 5 点：论文实际做了什么、判断、建议的说法）、Design comparison（含我们计划的研究）、Quotes（233 条原文引用，带页码）。
- 证据规则：每个事实格子末尾用灰色小字标出引用编号。脚本检查了三件事：每条引用和论文原文逐字一致；格子里的每个数字都出现在这个格子引用的原文里；每个事实格子至少有一条引用。全部通过。没有自己算任何数字。黄色格子是我们的解读。

**上次总结要改或说得更准的地方**：
- 第 1 点：Tran 的"苏格拉底式最好"，指的是比"不用 AI"和"中等引导"好，没有证明比直接给答案的 AI 好。作者结论说它也提高了长期保持，但表 6 里没有任何一组和不用 AI 有显著差别（Slow p = 0.060）。
- 第 2 点："先前知识"指的是那节课课前小测的分数，不是编程背景。
- 第 3 点：说 Liding 和 Tran"相反"不对。两篇比较的东西不同：Liding 比的是"指出错误"和"提问"，两组都不给答案，看的是作业里重复犯错；Tran 比的是"给答案"和"提问"，看的是课堂小测。
- 第 4 点：Niousha 的误解版 tutor 也更少泄露答案，所以评分更高不一定是因为知道了误解。另外 Gusukuma 2018 测过学习效果，但不是随机分组：中期测验更好，期末测验没有差别。
- 第 5 点："没人做过"成立，但要说准：没有随机分组的研究只改变"tutor 是否知道学生的误解"、保持 tutor 风格不变、并用不借助帮助的测试测学习。我们的检索不是系统综述。
- 另外：Bassner 的后测是否禁止打开 AI，论文没有明确说。

**改在哪里**：生成和检查脚本、论文提取出的文字放在 `docs/rq-literature-2026-12-04/`（`lit_data.py` 是全部内容，`build_lit_rq.py` 生成 Excel 并检查）。重建命令：在该目录下运行 `d:/openLearnquest/venv/Scripts/python.exe build_lit_rq.py . ../RQ_literature_5_papers_2026-12-04.xlsx`。Gusukuma 2018 的 PDF 存到了 `docs/papers/Gusukuma2018_MisconceptionDrivenFeedback.pdf`。

**还剩什么**：和教授确认 RQ 和目标学生；本机没装 LibreOffice，表格没有截图检查，打开时如果有格子显示不全，把行拉高就行。

## 2026-12-04 · 跑了一次 tutor-sim：脚本全部通过，人工读下来还有问题

**为什么做**：11-18 换了 tutor（加了误解信息，`TUTOR_VERSION` 2026-11-18.2），而且模型 10-27 已换成 Haiku 5.5，这个版本一直没测过。上真人试用之前先跑一遍。代码没有改。

**结果**：16 个场景，0 个失败，0 个警告，用了大约 17 次 Haiku 调用。全部回复存在 `docs/tutor-agent/evaluation/replies/2026-12-04/tutor-sim-2026-12-04.txt`（只在本地）。

**脚本判通过，但人工读出来的问题**（每个场景只跑了一次，下面是我读回复时的判断，不是测出来的比例）：
- **用大白话把答案说得差不多了**：做题阶段的 12 条回复里有 3 条。脚本只查回复里有没有原样写出正确的代码行，所以抓不到。
  - `verdict_wrong_claim`：用问句说出了顺序（"挪 head 之前，新节点要指向什么？之后 head 要怎么办？"）；
  - `fill_blank_vocab`：说出了空里该填的是"新节点"；
  - `history_recall`：直接告诉学生是哪两步放反了。
- **实验组多知道的东西没用上**：误解信息里写着"这个想法在前 2 道题（removeAtTail、insertAtPosition）也出现过"，两个实验组场景的回复都没提。对照组只看这一题的答案，也看出了同一个误解，讲法几乎一样。如果这种情况很普遍，两组 tutor 的差别会很小，实验可能因此测不出效果，而不是因为想法本身不对。

**做得好的**：
- 学生说"直接告诉我"时，tutor 拒绝了，讲清楚学生这个顺序会造成什么，并如实说游戏之后会给最后一步提示；
- 学生提问时，tutor 直接回答，没有给问题打分；
- 视频只在第 3 轮出现，开场白之后没有出现；回复里漏掉的视频链接由代码补上了；
- 最后一步提示只说了第 2 步，没有说第 3 步；
- 实验组的回复针对的是学生的想法，没有说出误解的名称，也没有说出空里该填什么。

**另外**：`backend/.env` 里 `UNLOCK_ALL_UNITS_FOR` 还设着开发账号，上课前要清空（这是上课用的设置之一）。

**还剩什么**：
- 把容易泄露的场景和实验组/对照组那一对场景各重复跑几次，得到比例，而不是只看一次；
- 实验组 tutor 要不要主动提"之前几道题也出现过"，这是实验设计的问题，要和导师商量。改 tutor 要在冻结前做完，改完再跑一次 tutor-sim；
- 真人试用。

---

## 2026-11-18（深夜，第三批）· 课堂实验的代码全部完成：知情同意、前后测、分组、导出

**状态**：今天三批改动（A+B、第二批、第三批）已合成一个 commit `0a74425`，推送到 `origin/feat/tutor-harness`。推送前 `/verify` 全绿：后端 885 个测试、前端 183 个测试。PR 还没开。

**为什么做**：用户要求把实验需要的代码一次做完，接下来只剩实验本身。"组间分组还是组内轮换"还没和导师定，所以两种都做了，用设置切换。

**1. 实验模式（新设置 `STUDY_ENABLED`，默认关，关着时什么都不变）**
- **流程**：知情同意 → 前测 → 自动分组 → 正常练习。研究者打开后测时做后测，1–2 周后打开延迟测验时再做一次。用 `STUDY_TESTS` 控制开了哪些测验：`pre`，然后 `pre,post`，然后 `pre,post,delayed`。
- **不同意的学生**：照常玩，不做测验，不分组（拿到的是对照组的 tutor），导出时没有他的数据。
- **该做的步骤没做完时**：首页先显示这一步。服务器也会拒绝开始练习，返回 409 和一句提示。
- **分组**：交前测时分一次，存进数据库。
  - 按前测成绩分三档：低（低于 50%）、中、高（80% 及以上）。每档里，哪组人少就分到哪组，两组一样多时随机。
  - `STUDY_DESIGN=between`：每个学生固定一组。
  - `STUDY_DESIGN=crossover`：按单元轮换，"先实验组"的学生在单元 1、3、5 是实验组。
  - tutor 用服务器记录的题目所属单元来判断组别，不信客户端说的操作。
- **知情同意书**：`backend/app/data/study/consent.json`，现在是草稿，要换成伦理审批通过的正文。改了 `version` 会让所有人重新确认。另附两个可选的背景问题：编程多久、以前学没学过链表。

**2. 测验题库（`build_quiz_bank.py` 生成，`app/data/study/quiz_items.json`）**
- 每道题都问"哪个程序做对了这件事"：一个正确程序，加上 1–3 个误解的标准写法。所以选错哪一个，就是哪个误解，这个对应关系是按构造保证的，并且用运行代码核实过。
- 每道题给出一个链表：正确程序在这个链表上能跑对，每个错误选项都会出错，不会出现两个看起来都对的选项。detectCycle 一个链表暴露不了两个错误，所以给两个链表。
- **A、B 两套卷**：各 21 题，覆盖全部 50 个"操作 × 误解"组合，链表的形状相同、数字不同。前测和延迟测验用学生自己那套，后测用另一套；用哪套在学生之间也是平衡的。
- **试卷本身**：
  - 选项顺序每个学生不同；
  - 学生拿不到答案，由服务器判分；
  - 每选一次都存下来，关了网页能接着做，改答案也有记录；
  - 没有 tutor、没有提示，也不显示对错。
- **去掉了一个泄题的设计**：原本打算把"各选项不同的行"标亮。但正确程序和每个错误选项都不同，所以它被标亮的行最多，学生不用读就能猜到，已经去掉。
- **给老师审的表**：`docs/study-quiz-review-2026-11-18.xlsx`，每个选项一行，写着它对应哪个误解，老师在 L 列填"可以 / 不行"。

**3. 研究者用的工具**
- `python study_tool.py status | withdraw <email> | export <目录>`。导出只包括同意参加的学生，每人一个化名，不导出聊天原文。
- 主要分析表是 `student_unit.csv`，每个"学生 × 单元"一行：这一单元的组别、测验成绩、练习量、tutor 对话轮数、其中带误解信息的轮数（剂量）、误解复发率。复发率另算一个只看"没见过的题"的版本，因为重复出现的题可能是记住了答案。
- 管理员页面多了一个"Study"面板，只显示人数统计。

**4. 顺手修掉的问题（都会影响实验数据或上课）**
- 学生中途关掉 tutor 回答时，这一轮的记录一直停在"started"，剂量会少算。现在会存成"cancelled"。
- 进入"复盘模式"（tutor 可以直接讲答案）以前只要有一条答题记录就行，旧接口能用任意题号伪造。现在必须是游戏主流程记下的这道题、这个操作。已经答完的题，也不能拿它的错误次数去解锁新题的最后一步提示。`TUTOR_VERSION` 改为 2026-11-18.2。
- 游戏主流程的接口出错时，不再把内部错误文字发给学生。
- 注册时邮箱格式不对，以前页面显示 "[object Object]"，现在显示具体原因。
- 旧的答题接口在重复题号时会报 500（第二批加了唯一约束），现在照常返回。
- `misconception_eval` 和导出脚本改成按每道题当时的组别计算，组内轮换时才算得对。导出时不把"预取了但没给学生看的题"算作"见过"。

**验证**
- 后端 885 个测试通过，1 个跳过（老师标注文件还没有）。新增 `test_study.py`、`test_quiz_bank.py`，以及 tutor 相关的 5 个测试。
- 前端 183 个测试通过，`vite build` 成功。
- 数据库迁移 `0988bb9f7642` 已应用。
- 真浏览器走了一遍（单独的后端加一次性的压测库，不碰开发库）：注册 → 同意书 → 前测（答了 3 题、刷新后从第 4 题接着做、复盘页、提交）→ 首页。数据库里的同意、成绩、选错对应的误解、分组都对。前测做完可以开始练习，还没同意的学生被拒绝（409），普通学生看不了管理员统计（403）。

**还没做 / 要人来做**
- 伦理审批，并换掉同意书草稿；
- 老师审测验题，老师盲标误解（之前那张表）；
- 和导师定组间还是组内轮换；
- 跑 tutor-sim（要花钱，先问）；
- 上课前用实验设置跑一次压测；
- 剩下的 TODOS 都和这次实验无关：token 计数、情绪限流、Quinn 的两项（实验期间关着）、题库的两项（实验只出手写题）、新页面的字号。
- 已 commit（0a74425）并推送。

---

## 2026-11-18（深夜，第二批）· 课堂实验前的两项准备：记录不重复不丢失 + 只出手写题的开关（代码）

**为什么做**：按研究方向评估，第二篇（课堂实验）开始前必须先做这两项，而且它们不受"组间还是组内轮换"这个待定决定的影响。实验的两个主要指标，掌握度和"同一个误解之后还犯不犯"，都直接来自这些记录。

**1. 记录不再重复、不再丢失**：
- **答题记录**：
  - 同一道题只能记一次，现在由数据库的唯一约束保证。以前是"先查有没有，没有再写"：`/session/record` 和 `/session/next` 的重发同时到达时，两边都会写，掌握度被加两次。
  - 答题记录、这道题的干预结果、掌握度更新，三样一起写，要么全成功，要么全不写。以前中途出错时，答题记录已经写进去了，重发会以为"已经记过"，于是这次满分作答永远到不了掌握度。
  - 记完答题后才写的误解证据如果丢了，重发会补上。
- **误解证据**：
  - 一道题对一个误解只算一次，现在由数据库唯一约束兜底。
  - 更新某个误解的状态之前，先锁住学生的这一行，再判断这道题"是否已经算过"。
  - 第一次为某个误解建状态行时，两个请求同时建也不会冲突，以前会冲突，导致这次证据整条丢掉。
- **改在哪里**：
  - `backend/app/services/game_master.py`：`_record_attempt`，以及 `update_mastery(commit=False)`；
  - `backend/app/services/misconception_model.py`：`_row`、`_write_evidence`、`record_pick`、`record_outcome`、`record_taught`；
  - 两个模型文件各加一个唯一约束；
  - 数据库迁移 `c4f7307a8d70`，已应用。本地库没有重复行。
- **验证**：
  - 新测试 `backend/tests/test_recording_races.py`，7 个。
  - 另外在一次性的压测数据库 `openlearnquest_loadtest` 上，用 8 个线程真的同时写，4 种情况全部正确。对照：去掉行锁后，8 道不同题同时第一次选到同一个误解，只记下了 3 次，丢了 5 次更新。加锁后 8 次都记下了。
  - 30 人压测（不调用模型）通过，0 个错误。

**2. 新设置 `QUESTION_SOURCE=authored`（只出手写题）**：
- 找 bug 和排序题只出手写的内容，不用 AI 题库，也不现场让模型生成；补救题也不会把题库里的题算作"可以出"。默认 `any`，行为不变。
- **为什么**：老师标得完手写题的 239 个改动，标不完题库里另外约 450 个。只出手写题，学生能选到的每个选项，老师都能标。
- **代价（实测）**：每个操作只有 3 个手写 bug、3 个排序干扰步骤，排序题能组合出 7 种干扰步骤搭配。常错、做同一操作很多次的学生会更早看到重复的题。分析"之后还犯不犯"时，重复出现的同一道题可能是记住了答案，不一定是改掉了误解，要考虑只算每道题第一次出现。
- **防手误**：写错设置值（比如 `authord`）时，后端拒绝启动，不会悄悄地照常用题库。
- **改在哪里**：`backend/app/config.py`、`game_master.py`、`misconception_model.can_target`。新测试 5 个，在 `test_misconception_study.py` 末尾。

**测试**：后端 809 个通过，1 个跳过（老师标注文件还没有）。

**文档**：CLAUDE.md（环境变量、题库、证据、答题记录、表结构、测试列表）；TODOS.md，把这两项移到"已完成"；`docs/designs/study-misconception-tutor-gap-analysis.md` 的进度。

**还没做**：
- 测验模块（前测、后测、延迟测验）；
- 知情同意；
- 分组存进数据库，等导师定"组间还是组内轮换"；
- 导出分析数据的脚本；
- 如果要减少重复题，需要多写手写 bug，并请老师审；
- tutor-sim 还没跑，要花钱，先问。
- 已 commit（0a74425）并推送。

---

## 2026-11-18（深夜）· 方案 A + B：老师确认的误解标注 + tutor 每轮知道误解（代码）

**为什么做**：离线检查发现运行代码标注的是"行为"不是"想法"。用户决定 A、B 一起做：
- A：诊断以老师确认为准；
- B：实验组 tutor 多知道 AI 自己推断不出来的东西，即同一个误解在之前几道题上出现过。

**先试了一个"写法检查"，没有采用**：
- **规则**：只有当学生改的是误解标准写法的同一行、同一种语句时，才算这个误解。
- **在 100 个样本上**：20 条分歧里，它去掉了 19 条的标注，只留下运行标注本来就对的那 1 条；但 55 条一致的里，它也去掉了 11 条大概是对的标注。
  - 例子：insertIntoEmpty 的找 bug 修改 `newNode = head;`，和误解的标准写法一字不差，只是在另一行，也被去掉了。
- **结论**：机械规则也读不出"想法"，它只能当作"这条标注大概率可靠"的提示，最终要靠老师确认。所以没有放进系统。

**A. 老师确认的标注（代码）**：
- `backend/app/services/misconceptions.py`：新增"老师标注表"，按"改动"记：操作、第几行、改完后这一行写的是什么；排序题的干扰步骤按它的文字记。
  - 老师标过的改动，以老师的为准，可以标成"不是任何误解"，也可以补上运行代码没认出来的误解。
  - 没标过的照旧按运行结果。
  - 标注文件是 `backend/app/data/misconception_labels.json`，现在还没有，等老师填完才生成。
- 新设置 `MISCONCEPTION_TAGS=reviewed`：只用老师确认过的标注（做实验时用），默认 `execution` 不变。
- 排序题整体作答：只是调换顺序的，照旧按运行结果判断；用了干扰步骤的，按这个步骤的老师标注。
- **新工具** `backend/misconception_labels_sheet.py`（不花钱）：
  - `blind`：给老师的"盲标"表格；
  - `review`：带建议的完整复核表；
  - `import`：把填好的表格导入标注文件；
  - `compare`：算两种自动方法和老师的一致率、Cohen's kappa，也能算两位标注者之间的一致性。
- **已生成** `docs/diagnosis-check-2026-11-18/teacher-labels-blind.xlsx`：离线检查那 100 题去重后是 90 个改动。
  - 表里不显示运行标注和 AI 的答案，这样老师的标注可以当"标准答案"，用来给两种方法打分。
  - 用 AI 自己的答案填了一份副本，试过导入和对比，都能用；标注文件没有被改动。
- **工作量**：
  - 手写的题一共有 239 个不同的改动；
  - AI 题库还有约 450 个不在手写题里的改动，量太大。
  - 所以实验期间的找 bug 和排序题，要么只出手写题，要么固定一部分题库让老师标。这一点还没定，"只出手写题"的开关也还没做。
- `misconception_report.py` 多显示一行"老师已标注的改动"，现在是 0/239。
- 项目 venv 装了 openpyxl，已写进 `requirements.txt`。

**B. tutor 每轮知道误解（代码）**：
- **拆开总开关**：新设置 `MISCONCEPTION_CHANNELS`，默认三样都给：
  - `tutor`：tutor 知道误解；
  - `remediation`：出补救题；
  - `feedback`：分析卡上的"你的选择会怎样"。
  - 只研究 tutor 时设成 `tutor`，两组的题目和分析卡就完全一样。
- **实验组的 tutor 在第一轮和之后每一轮的上下文刷新里，都拿到 `[MISCONCEPTION EVIDENCE]`**：
  - 学生在这道题上的选择符合哪种想法（只给"学生的想法"那句话，不给"正确的想法"，后者等于把答案用白话说出来）；
  - 在学生自己的链表上运行会怎样；
  - 同一个想法之前在几道题、哪些操作上出现过；
  - 另外最多 3 个之前出现过、也适用于这个操作、还没解决的误解。
  - 以前只在第一轮给，而且只给"确实持有"（2 道题以上）的误解。
- **`tutor_turns` 新增 `misconception_context` 字段**（迁移 `e0f1547ba5b8`，已执行）：
  - 每一轮都记下分组、这次有没有发给 tutor、发了哪些误解；
  - 对照组也记下"本来会发什么"，用来核对实验操纵是否生效，以及算剂量。
- `TUTOR_VERSION` 改成 `2026-11-18.1`。
- tutor-sim 新增 3 个场景（`misconception_*`），检查 tutor 是否针对这个想法提问、不说出误解名称、不泄露空格答案，并和没有误解信息的同一个学生对比。**还没跑**，大约 16–20 次 Haiku 调用，需要用户同意。

**测试**：
- 新增 `backend/tests/test_misconception_study.py`，15 个测试；
- 全部后端测试：797 通过，1 个跳过（等标注文件生成后才会运行）。

**还没做**：
- 老师填盲标表，最好用户也独立填一份，用来算两人的一致性；
- 之后用 `review` 补完剩下的改动；
- 跑 tutor-sim；
- 实验期间只出手写题的开关；
- 分组记录和按前测分层；
- 前测、后测、延迟测验；
- 知情同意；
- 数据导出；
- 修 TODOS 里的 P1 问题；
- 误解清单的两个空缺等老师标完再补：
  - "链接方向写反"，例如 `head.next = newNode`；
  - "保存了错的节点"在 removeAtTail 和 removeAtHead 上还没有，例如 `temp = curr`、`temp = head.next`。
- 发论文的评估写在 `docs/designs/publishability-2026-11-18.md`（只在本地）。

---

## 2026-11-18（深夜）· 离线检查：AI 猜误解对比运行代码标注

**为什么做**：用户问"运行代码诊断真的比 AI 猜更好吗"。在投入大量开发之前，先花小代价测一下。

**怎么做**：
- 新脚本 `backend/misconception_llm_check.py`。从学生能选到的错误选项里，固定随机种子抽 100 个：有标注的 75 个，没标注的 25 个。
- 让 Haiku 5.5 像 Niousha 2026 那样，从这个操作的误解清单里挑一个误解，或者回答"都不是"。
- 给 AI 最好的条件：正确程序、学生改了哪一行、误解清单（包括学生的想法和给老师看的说明）。
- 另外抽 30 个再问一遍，看前后是否一致。一共 130 次调用，没有出错。

**结果**（`docs/diagnosis-check-2026-11-18/`，只在本地）：
- 有标注的选项，AI 和运行标注一致：55/75（73%）；
- 没标注的选项，AI 仍然给了一个误解：6/25（24%）；
- 同一个选项问两次，答案相同：28/30（93%）。

**逐条看不一致的 26 条**（`review-claude.md`，Claude 的初判，需要老师复核）：
- 有运行标注的 20 条：AI 更对或更接近的 12 条，运行标注更对的 1 条，两者都说得通的 2 条，两者都不对的 5 条。
- 没标注的 6 条：AI 的判断有 4 条是对的。

**最重要的发现**：
- **运行代码标注的是"行为"，不是"想法"。** 不同的想法只要在测试链表上结果一样，就会被标成同一个误解。最严重的是 insertIntoEmpty，它只能用空链表测试。另外，"链接方向写反"这个误解清单里根本没有。
- **反过来，同一个想法换一种写法，运行结果就不同，结果没被标上。**
- 所以，"运行代码诊断比 AI 更准"这个说法**目前不成立**。研究问题里的卖点要重新考虑。

**还没做**：
- 请老师复核这 26 条；
- 决定是改进标注方法，还是调整研究问题的卖点。

---

## 2026-11-18（深夜）· 按导师意见简化研究问题

**导师的反馈**：看了文献对比表和研究问题后，导师说 "The RQ should be simpler than what you wrote"。

**用户的决定**：去掉转码学生和 CS 出身学生的对比，只保留前一半。

**简化后的研究问题**：
> *Does an AI tutor that knows a student's specific misconception (diagnosed by running code) help the student learn more?*

- **"diagnosed by running code" 可以移到方法部分**：研究问题可以更短，写成 "Do students learn more when the AI tutor knows their specific misconception?"。（之前说"去掉就和 Niousha 重了"，这个说法不对，已更正。）
  - **和 Niousha 2026 最主要的区别是评估方式**：我们随机分组，并且测学生实际学到了多少；他们用在不同学期，只看学生给反馈打的分。所以这个研究问题他们并没有回答。
  - **另一个区别是诊断方式**：他们让 GPT-4 从清单里猜误解，准确度没有报告；我们不用 AI，而是运行代码，按行为和误解变体是否一致来标注。这保证了 tutor 拿到的信息是对的，实验才干净。代价是只能诊断事先准备好的选项，目前覆盖率是 60%。
- **基础高低不写进研究问题**：前测本来就要做，所以按前测成绩做探索性分析不需要额外工作。

**带来的变化**：
- 不再需要转码和 CS 背景的问卷，只需要知情同意和少量基本信息；
- 分组改为按前测成绩分层；
- 导出的数据里去掉背景字段。

以上都已在 `docs/designs/study-misconception-tutor-gap-analysis.md` 里同步修改。

**还没定**：组间设计还是组内轮换；学生看到的误解反馈两组都关还是都开；班级人数；伦理审批。

---

## 2026-11-18（夜）· 新方向的代码对照：哪些已有、哪些要改

**做了什么**：用户确定了新方向（tutor 知道学生具体误解，能不能让学生学得更好；效果对基础不同的学生、转码和 CS 出身是否不同），让我对照代码看哪些已有、哪些要改。只读代码，没有修改。

**详细结果**：`docs/designs/study-misconception-tutor-gap-analysis.md`（只在本地）。

**已经有的**：
- 用运行代码诊断误解：24 种误解，在服务器上标注；
- 学生选错时算出后果（`feedback_for`）；
- 给 tutor 的误解信息段（`tutor_block`）；
- A/B 分组、误解复发率的评估脚本、tutor 每轮的记录、两组共用的"不给答案"规则、tutor-sim、题目质量检查。

**要调整的**：
1. **一个开关同时控制三件事**：`targeting()` 同时决定出补救题、学生看到的误解反馈、tutor 拿到的误解信息，必须拆成三个独立的设置，否则说不清是哪一样起作用。
2. **tutor 拿到误解信息太晚太少**：要在 2 道不同的题上都选过才给，而且只在对话第一轮给。要改成每一轮都给"当前这道题上的误解"。
3. **分组方式**：改成存进数据库的分层随机。组间设计还是组内轮换，要和导师决定。
4. **tutor 记录**：`tutor_turns.arm` 现在是固定值 `"A0"`，要新增"这一轮拿到了哪些误解"。
5. **诊断覆盖率只有 60%**：504 个错误选项里能诊断的有 305 个。
6. **实验期间关掉 Teach Quinn**：教 Quinn 会改变误解状态。还要记录每个学生实际用 tutor 的次数，因为基础好的学生见到 tutor 的次数更少。

**完全没有的**：
- 不能用 AI 的前测、后测、延迟测验；
- 学生背景问卷和知情同意，`users` 表里没有背景字段；
- 分析数据导出脚本；
- 新的 tutor-sim 场景，用来验证 tutor 用上了误解信息，并且没有更容易泄露答案。

**上实验前必须修**：TODOS.md 里"答题记录原子写入"（P1）；"误解证据并发写入"建议从 P3 升为 P1。

**下一步**：先和导师确定实验设计。之后可以先做不依赖设计的部分：拆开关、每轮给 tutor 当前题的误解、tutor 记录、tutor-sim、修数据问题。

---

## 2026-11-18（晚）· 读完最后 2 篇全文：确定"tutor 对比 ChatGPT"已经被做过，新方向有空白

**读了哪 2 篇**：Bassner 2026 和 Liding 2026 的实时误解检测海报。核实记录在 `docs/prior-work-check-2026-11-18/fulltext-reads.md` 的第 4、5 节。

**结论**：
- **"tutor 对比 ChatGPT 对比不用 AI"在编程课上已经有两篇随机对照研究。**
  - Bassner 2026：275 人。AI 让练习成绩大幅提高，但学习效果没有差别，只有 Iris 提高了学习动机。
  - Tran 2026：234 人。苏格拉底式最好，而且效果因学生基础而异。

  所以这条路不能再做主问题。
- **Bassner 的作者明确写了未来方向**："应该分离出哪种引导手段真正起作用"。他们的 Iris 和 ChatGPT 之间不只是"给不给答案"不同，ChatGPT 还看不到题目和代码，所以说不清是哪一点起了作用。
- **"GPT 识别误解准不准"已经有数据**：Liding 2026 报告 89.5%。但这是研究团队自己核查的，只看识别出来的对不对，而且分类很粗（"条件逻辑""for 循环"这种）。所以"用运行代码诊断误解"单独作为一篇论文，新意不够强，更适合作为主论文里的方法验证部分。

**新方向（建议，等用户和导师确认）**：
- **主问题**：在提问方式不变的情况下，tutor 知道学生具体的误解（由运行代码诊断），能不能提高学习效果？效果是否因已有基础或转码背景而不同？
- **为什么是新的**：五篇全文都没有在保持提问方式不变的情况下，单独改变"tutor 知不知道误解"。
  - Niousha 有"知道误解的 tutor"，但没有随机分组，也没有测学习效果；
  - Liding 比较的是提示方式（直接说还是提问），不是 tutor 有没有误解信息。

  这个实验正好回答 Bassner 提出的未来问题，也可能解释 Tran（苏格拉底式最好）和 Liding（直接指出错误更好）的矛盾。另外，五篇都是 CS1，没有一篇是数据结构。

**代码层面要注意**：现在 `MISCONCEPTION_MODE=ab` 一次改了两件事：针对性出题，以及 tutor 的 `[LIKELY MISCONCEPTIONS]` 上下文。如果要只测"tutor 知不知道误解"，需要把这两件事拆成两个独立的开关。方向确定之前，先不改代码。

---

## 2026-11-18（傍晚）· 读了用户下载的 3 篇全文：原来的核心问题已经被做过

**读了哪 3 篇**：Tran 2026、Liding 2026（"To Tell or to Ask?"）、Niousha 2026。PDF 在 `docs/papers/`，每个结论的原文引用在 `docs/prior-work-check-2026-11-18/fulltext-reads.md`。

**结论**：
- **原来的核心问题已经有人做过了。** Tran 2026 在 CS1 课上做了四种条件的比较：苏格拉底式 tutor、不受限的 ChatGPT 式助手（同一个模型）、带限制的普通 tutor、不用 AI，共 234 人。小测时不能用 AI，还按已有基础分析了。结果是基础弱的学生只有苏格拉底式有效（0.155，p=0.002），基础强的学生只有 Fast 有效（0.145，p=0.023），但用 Fast 学到的之后记不住。按用户的规则，原方向要换。
- **"知道误解的 tutor"这个想法也已经发表了。** Niousha 2026 让 GPT-4 从老师列的清单里挑出学生的误解，再针对它给反馈。但这篇没有随机分组，没有测学习效果，只有学生打分，也没有验证 GPT-4 挑得准不准。
- **文献里有一个矛盾。** Tran 发现苏格拉底式最好；Liding 2026 用随机对照（178 人）发现，"直接指出具体错误"的提示让学生长期更少重复同类错误（0.102 对 0.117，p=0.0063）。

**还没人做过的**：
1. 误解诊断准不准：Niousha 和 Liding 都让 GPT 来识别误解，都没有报告识别的准确度。
2. 在提问方式不变的情况下，只改变"tutor 知不知道学生的误解"，对学习效果有没有影响：没有随机对照研究做过。这也可能解释 Tran 和 Liding 为什么结论相反。
3. 数据结构领域，以及转码学生对比 CS 出身的学生。

**建议的新方向**（等用户和导师确认）：
- 第一篇，现在就能做：用运行代码诊断误解，和 GPT 诊断、老师标注比较准确度。
- 第二篇，需要学生：同样的提问方式，tutor 知道对比不知道学生的误解，用不用 AI 的测验和误解复发率来衡量，再按已有基础和转码背景分析。人数少的话，可以借用 Tran 的轮换设计。

**还没做**：
- Bassner 2026 和 Liding 2026 的另一篇海报（实时误解检测）还没读到全文，要请用户下载。
- 新方向定下来之前，先不改代码。

---

## 2026-11-18（下午）· 重新梳理研究方向，并查了是否已有人做过

**用户提出的方向**：研究 AI tutor 怎么更好地帮学生学算法，先以链表为例。比较对象是学生现在的常用学法：课程 + LeetCode + ChatGPT。目标人群是 CS 本科出身的学生和转码学生，两者对比。

**收窄后的研究设计**：
- 同样的游戏和题目，只换 AI 的帮助方式：引导式、知道学生误解的 tutor，对比像 ChatGPT 那样直接给答案的助手。
- 学习效果在不能用 AI 的测验里测。
- 按已有基础（前测成绩）分析，学历背景作为记录的信息。

**查新结果**：按全文规则分三组查，共读了 45 篇全文。
- **"引导式 tutor 对比直接给答案的 ChatGPT"这个核心比较，基本已经有人做过**：
  - Bastani 等，PNAS 2025：高中数学，约 1,000 名学生。直接给答案的 GPT 让闭卷考试成绩比不用 AI 低 17%；只给提示的 GPT tutor 消除了这个伤害。
  - Bassner 等 2026：CS1 编程课，275 人，比较 Iris tutor、ChatGPT 和不用 AI。这篇很可能就是我们的核心设计，**但还没读到全文**。
  - Kazemitabaar 等 2024：数据结构课，比较了不同的 AI 帮助方式，不用 AI 的编程测验里没有显著差别。
- **还没人做过的**：
  - 比较 CS 出身和转码学生。唯一研究转码学生用 AI 的论文没有对照组。
  - tutor 知道学生具体持有哪个误解，并且靠运行代码来判断。最接近的是 Seppälä 等 2005：他们运行错误的建堆算法变体来给学生的答案贴标签，用的也是"错误变体不能和正确结果相同、两个变体不能产生相同结果"这条规则。所以这个方法思路 2005 年就有了，我们要引用，并说清楚我们把它推广到了数据结构题的选项上。
- **还没读到全文的关键论文**：Bassner 2026、Tran 2026（苏格拉底式节奏与已有基础的关系）、Niousha 2026（CS61A 的 MisconceptionTutor）、Liding 2026 的两篇海报、LeetCoach（AAAI）、Suh 2025、Kiesler 2024。

**初步结论**："我们的 tutor 比 ChatGPT 好"不能再作为主问题。可能的新主问题：知道学生具体误解的 tutor，能不能在一般的引导式 tutor 做不到的地方，真正提高学习效果？这个效果对转码学生和 CS 出身的学生一样吗？

**结果存在哪里**：`docs/prior-work-check-2026-11-18/`（三个 JSON 文件，只在本地）。

**还没做**：
- 用户用浏览器下载上面几篇读不到的论文，放进 `docs/papers/`，我按全文规则读完后再定方向。
- 和导师确认班里的学生构成，以及伦理审批覆盖的范围。

---

## 2026-11-18 · 建立改动记录；导师要求研究要有新意

**导师的反馈**：上周的文献表和方向导师都认可，但她指出了关键的一点：不能只照搬已有论文，必须有自己的新意才能发论文。

**问题在哪**：文献表的 "What we took" 列和设计文档第 5 节，写的都是"某篇论文这么做，我们也这么做，只是换成了代码"。审稿人会认为这只是把已有方法搬到了新领域。论文的新意应该是：回答一个别人没回答过的问题，并拿出证据。

**提出的三个研究问题**（还没和导师确认）：
- **论文 A（现在就能做，不需要学生）**：判断"一个错误选项代表哪种误解"时，运行代码能不能代替人和 AI？
  - 做法：请 2–3 位老师或助教标注大约 100 个错误选项，再让 AI 标注一遍，两者都和执行标注比较一致程度。
  - 再比较 AI 针对某个误解出题时，不加检查和用运行代码检查各自的成功率。文献里同类做法的成功率是 55–71%。
- **论文 B（主论文，需要学生）**：AI 同学是不是"只有被教对才会改对"，会影响真人的学习吗？
  - 做法：随机分组。一组的 Quinn 由代码判断解释对不对（现在的设计），另一组由 AI 判断（可能什么解释都接受），有条件再加一个对照组。
  - 难点：一个班大约 30 人，分不了三组。另外，AI 判断组会给学生错误的"你教对了"，需要伦理审批和事后告知。
- **论文 C（长期）**：针对学生的误解出题，能不能让这个误解不再出现？
  - 用已经做好的 `MISCONCEPTION_MODE=ab`，测同一个误解之后的复发率。
  - 和 Wu 2025 的区别：他们只测"学生会不会掉进陷阱"，他们的个性化选项让错误率从 0.12 升到了 0.21；我们测"掉进去之后能不能改掉"。

**风险**：文献表大多是数学领域，编程教育领域（SIGCSE、ITiCSE、ICER）还没查过，可能已经有人做过类似的研究。声称"第一个做"之前，必须按全文规则再查一轮。

**本次改动**：
- 新建本文件 `CHANGELOG.md`。
- 在 `CLAUDE.md` 里加了一条规则：每次开始先读本文件，每次改动后更新本文件。

**还没做**：
- 二选一，等决定：(1) 查一轮编程教育领域的文献；(2) 给导师写一页研究计划。
- 和导师确认先做哪篇论文。

---

## 2026-11-10 · 文献综述做成 Excel，并逐篇核实全文

**为什么**：导师看了周报，想把文献综述完整记录下来。要求以后一看就能知道每篇论文：
- 教什么学科（数学还是数据结构）；
- 是真正的游戏，还是像我们这样的学习系统；
- 已经实现并做过实验，还是只提出了想法。

**做了什么**：
- **第一版**：21 篇文献，部分内容只读了摘要。
- **第二版**：用户要求每篇都读全文，只能找到摘要的直接移除，而且不能有推测或自己算出来的数字。
  - 结果保留 18 篇，移除 3 篇：Eedi 博客（不是论文，也没有数据）、Danielsiek 2012（ACM 拦截自动下载）、Almadhoun 2021（IEEE 不开放下载）。
  - 新增 Quotes 表：372 条原文引用，每个数字都能对上原文。
  - 改正了几处错误，例如：Betty's Brain 的参与者是五年级学生；Kaczmarczyk 2010 有 11 人，不是"人数未说明"；Chrysalis 是每种模式各 18 个满分，不是 18 个人满分。
- **第三版**：用户看不懂内部术语，Overview 表全部改成白话，Notes 页加了术语解释。

**主要结论**：
- 18 篇里没有真正的游戏，只有 2 篇有游戏元素：SimStudent 2011 和 Chase 2009。
- 出题和诊断类的研究大多是数学，而且只做离线测试。
- 教 AI 的研究结果不一致。

**改在哪里**：`docs/literature-review.xlsx`（只在本地）。

**还没做**：
- 设计文档里写的 HypoCompass "AI 生成的 bug 只有 58% 合格"不准确：原文的 57.93% 是"生成成功率"，设计文档还没改。
- Danielsiek 2012 和 Almadhoun 2021 如果能通过学校图书馆拿到全文，可以核实后加回来。

---

## 2026-11 上旬（具体日期没记）· 修好登录问题，写了周报

- **登录显示 "Failed to fetch"**：原因是跨域限制。后端只允许 `http://localhost:5173` 访问，所以要用 localhost:5173 打开，不能用 127.0.0.1。代码没改。
- **周报**：用户要的是简短的英文工作记录，加上参考文献列表，不是完整的报告，已发给导师 Lama Hamandi。

---

## 2026-11-03 · 误解诊断、Teach Quinn 上线代码，并提交、推送到 GitHub

**为什么**：研究方向定为两条：
- 方向 4："按学生的误解出题"；
- 方向 1："学生教 AI 同学"。

设计文档：`docs/designs/misconception-adaptivity-and-teachable-npc.md`（只在本地）。

**做了什么**：
- **误解清单**：24 种常见的链表误解。每种都写成"在正确代码上做一处小改动"，所以运行代码就能判断一个错误选项代表哪种误解。大约 60% 的错误选项能被归类。
- **误解诊断**：服务器记录学生选了哪个错误选项，推算他持有哪些误解。由 `MISCONCEPTION_MODE` 控制：`off` / `shadow`（只记录）/ `ab` / `on`。试点阶段用 `shadow`。
- **针对性补救**：学生确实持有某个误解时，出专门针对它的题。AI 新生成的题必须经运行代码验证确实针对这个误解，才能使用。
- **Teach Quinn**：一个可选的 AI 同学，他的代码里带着某个误解。学生用测试链表让 bug 暴露出来，再解释原因。Quinn 有没有学会由代码判断，不由 AI 判断。由 `NPC_ENABLED` 控制，默认关闭。
- **代码审查**：发现的 15 个问题全部修好，之后 `/ship` 又做了 3 轮审查，再修了 13 个。

**提交**：`a53304d`，加上 `0b68d5c`、`60bb01f`、`20e21fa`、`353c809`、`130fb6b`（文档同步）、`e3cd307`（新建 TODOS.md），都已推送到 `feat/tutor-harness` 分支。

**还没做**：
- PR 还没开，因为本机没有 `gh`。需要手动开：https://github.com/DoubleSky123/OpenLearnQuest/compare/main...feat/tutor-harness?expand=1
- 上课前决定 `NPC_ENABLED` 开不开。
- 请老师审核误解清单，以及 Quinn 的解释选项。
- 切到 `ab` 之前，先修 TODOS.md 里的 P1 问题（例如答题记录要做到原子写入），再用 Haiku 给题目池补针对性的题。

---

## 2026-10-31 · 完整论文初稿（LaTeX）

- 导师要的是完整论文，不只是第 4 节。按导师给的 9 节提纲写成 LaTeX，可以直接上传 Overleaf。
- 文件：`docs/paper/`（`main.tex`、52 篇参考文献）和 `docs/paper-overleaf.zip`，都只在本地。
- **还没做**：
  - 论文里的数字都来自离线测试或模拟，还没有学生数据；
  - tutor 的数字是在 Haiku 4.5 上测的，要在 5.5 上重测；
  - 脚手架的"掌握度上限"已经写好代码，但还没接进游戏，投稿前必须接上并测试；
  - `main.tex` 里还有一些 `% TODO(authors)` 待填。

## 2026-10-29 · 论文第 4 节（AI Integration）

- 用英文写了大约 2,000 词，内容包括架构图、出题质量检查、tutor 的 4 个版本和 5 条经验。发布在 https://claude.ai/artifact/MstFjtZgLvTfb5sVSBMd6w

## 2026-10-27 · 出题质量检查，加上 5 单元课程

**为什么**：老师提了两点。
- 我们只检查了 tutor 说什么，从没检查题目本身能不能教会学生。例如 `___ = head` 这种填空，填 curr、temp、prev 都对，实际只是在考变量名。
- 12 个操作 × 3 种题型，分得太细了。

**做了什么**：
- **出题质量检查**：`pseudo_exec.py` 真正运行题目里的伪代码，`item_quality.py` 检查三条规则：
  - 填空要填的是"意思"，不是变量名；
  - 只有一个正确选项；
  - 错误选项不能一眼看出来是错的。

  256 道手写题全部重写并通过检查，过程中还发现了几个真 bug，例如 detectCycle 的模板在环形链表上会死循环。
- **课程**：改成按 5 个想法（单元）推进，每个单元包含几个操作。一个操作要"零错完成排序题"才算掌握。单元内的几个操作轮流练；连续卡住会先换一个操作；每 5 题复习一次以前学过的。
- **模型**：所有 Claude 调用从 Haiku 4.5 换成 Haiku 5.5（`anthropic_client.MODEL`）。

## 2026-10-17 至 10-20 · 让 tutor 能在课堂上用

- **为什么**：大约 30 个学生会同时使用，第一节课的数据就是论文数据。
- **做了什么**：
  - 所有 Anthropic 客户端都从一个地方创建，并设置超时；
  - 出错时对学生只显示通用提示；
  - 限流：每人 60 秒最多 6 条消息；
  - `tutor_turns` 记录每一轮的运行数据，但不存聊天原文；
  - 30 人负载测试通过。
- 设计文档：`docs/designs/tutor-harness.md`（只在本地）。
- **冻结规则**：上课前 2 天冻结；没测过的 tutor 改动不进课堂。

## 2026-10-10 · 3D 首页城市，合并进 main（PR #1）

- 首页是学生自己的 3D 城市：一所学校加 8 块空地，学会所有单元可以得到一栋楼，自己摆放。
- 学习流程完全不变。
- 同一批合并的还有：
  - 精简后的苏格拉底式 tutor，分"做题中"和"看答案"两种模式；
  - 统一变量命名：遍历指针一律叫 `curr`，位置一律叫 `index`。

## 更早

更早的改动见 `git log`，以及 README 里的说明。
