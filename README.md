# 科学馆双席合讲工作台

馆员从本课大纲和两席题稿校对可合讲的原稿修订。甲、乙讲解员可在各自的网页独立选题。带班员用实际选题号签存提示和原稿出处，交班时按合讲单原号复领。

## 本机运行

需要 Python 3.11 和标准库。运行命令应在项目根目录执行。初始化把 `samples/lessons.json` 中尚未登记的课次导入馆务库。重复运行保留已有课次、修改过的草稿、冻结校对及办理记录。两席各用独立的 SQLite 文件，服务只绑定本机回环地址。三个进程使用同一个本机内部请求密钥。

```sh
python3 -B -m editor.server init --db editor.sqlite3
```

分别启动甲席、乙席，再启动馆务。三个进程各打印自己的 `READY` 地址。

```sh
python3 -B -m editor.server desk --seat L --db left.sqlite3 --port 8121 --key prism-local
python3 -B -m editor.server desk --seat R --db right.sqlite3 --port 8122 --key prism-local
python3 -B -m editor.server editor --db editor.sqlite3 --port 8120 --key prism-local --left http://127.0.0.1:8121 --right http://127.0.0.1:8122
```

馆务从 8120 的首页开始，两席从各自的首页输入课次。使用 `prisms` 样例时，初发填甲 `A,B`、乙 `X,Y`，改版填甲 `A,C`、乙 `X,Z`。可在初发时各保留一张旧页。改版后原页仍可办理 A 和 X，旧 B 和 Y 已失去首次选择资格。两席各自的原选题号用于带班签存。

## 一场课的办理顺序

1. 录入课次大纲、具名主题和两席题稿。改稿产生新修订。
2. 计算并预览合法题对。两稿覆盖主题的并集必须覆盖全部必讲主题，且该甲乙对不能有互斥说明。
3. 确认预览，冻结当时的原稿修订。两席初发菜单必须非空，全部交叉题对都已通过冻结校对。
4. 在馆务页提交两席的新菜单。课次始终沿用初发的冻结校对。
5. 按逐席安全路径办理，每一步以席端实际落地为准。没有安全路径时，起步的菜单保留。已经发生首次选择时，有效可配范围收窄到该原题。排除原题的目标冲突时，保留已有实选与当时实际安全菜单。
6. 两席可从刷新页或仍具选择资格的旧页办理。原表单绑定课次、席别及原稿修订，保留题的资格在逐席更换期间连续有效。题目撤下后再次开放时，请用新页办理。馆务暂不可达时，两席仍能独立受理本席页面。
7. 带班员录入两条原选题号。签存前从两席核对实际选择、修订与相容性。
8. 按甲乙席序编排，同一题下的提示维持作者输入顺序。持久封存后返回合讲单号。
9. 接班人按原号复领固定合讲单。讲解员也可在席端按原选题号复领。

## 公开网页与表单

请求表单为 `application/x-www-form-urlencoded`。以下路由返回服务端 HTML。标识使用字母、数字、连字符或下划线，精确区分大小写。题号在席内唯一。课次、位置、选题号和修订都按显式身份核验。

| 服务 | 请求 | 字段及结果 |
| --- | --- | --- |
| 馆务 | `GET /review`、`POST /review` | `lesson`。录入时给 `data` JSON，留空则校对当前已登记稿件。预览返回 `data-preview`，可用 `GET /review` 带 `lesson`、`preview` 原号复看。 |
| 馆务 | `POST /review/confirm` | `lesson`、`preview`。返回 `data-review`，确认时沿用预览所见的修订。 |
| 馆务 | `GET /issue`、`POST /issue` | `lesson`、`review`，提交时再带 `left`、`right`，值为各席逗号分隔的题号。返回发题号。席端失答时以同课次、同校对和原菜单重投。 |
| 馆务 | `GET /change`、`POST /change` | 提交 `lesson`、`left`、`right`，题号与初发格式相同。已有改版号可随同一目标提交 `number`。变更原号的目标会被拒绝。 |
| 馆务 | `GET /change/status`、`POST /change/resume` | `lesson`、`number`。查单可核回已实际生效的步骤。续办用原单目标继续发布。待核与办理中为 202，冲突为 409，两席实际都到目标才返回已生效。 |
| 馆务 | `GET /retire`、`POST /retire` | `lesson`、`choice`、`request`。甲席原选题号与馆员请求号；凭相同字段办理、续办或复领。办成时返回甲席新菜单开放的题。 |
| 馆务 | `GET /retire/status` | `lesson`、`request`。按原请求号查回办理状态、挡办原因及重开的题。 |
| 席端 | `GET /menu`、`POST /choose` | 读取 `lesson`，用原页的 `lesson`、`form` 和按钮 `ref` 选定一次。同原题重投返回原回执，别题或已撤首次提交返回 409。 |
| 席端 | `GET /receipt` | `lesson`、`number`。读取本席固定首选结果。 |
| 带班 | `GET /brief`、`POST /brief` | 提交 `lesson`、`left`、`right`，后两字段为席端原选题号。缺实选或题对不符返回 409。 |
| 带班 | `GET /brief/read` | `number`。读取原封存件。 |

未知单号和不存在的课次或预览返回 404，格式或引用错误返回 400。校对结果为空时仍可预览和冻结，初发须能形成合法的非空交叉积。改版步骤身份包括课次、席别、原改版号和步骤号。请求已发时仍需核回实际生效。席端以原步骤查回当次结果，并另行提供当前菜单和实选。甲席退号规则见 `RETIRE.md`：每课最多成功一次，退号与用原号签存至多一方胜出。

录入形状见 `samples/lessons.json` 中的单个对象。`topics` 和 `required` 为具名主题列表。`drafts` 可只放本次新增或修改的题稿，每件用 `seat`、`topic`、`title`、`topics`、`cues` 定义，`seat` 为 `L` 或 `R`。大纲与 `exclusions` 用本次提交的完整值。互斥条目允许反向填写，两席题号相同时用 `L:题号` 或 `R:题号` 消除歧义。校对按甲题号、乙题号排序，主题与题对是精确集合运算，无随机种子、单位或舍入。

## 正常回归与演示

```sh
python3 -B check_project.py
python3 -B -m editor.server demo
```

完整入口运行 `tests` 下的确定性 unittest 回归。`test_issue.py` 核对主题覆盖、互斥方向、空预览、重复初始化和初发交叉积。`test_change.py` 核对实际菜单每个前缀、暂停或失答的步骤、旧页、无安全路径以及先发生的实选。`test_restart.py` 停止并重启独立馆务进程后按原号核回和续办。`test_brief.py` 核对缺席、相容性与原稿出处。演示在临时目录启动三套持久状态与三个本机 HTTP 入口，从校对走到复领，打印实际题对、目标菜单和封存结果。