# Web 重启后的会话标题与 MCP 工具注册

在本地工作区复现了 [#24](https://github.com/czh869452912/deepseek-harness-win7/issues/24) 和 [#25](https://github.com/czh869452912/deepseek-harness-win7/issues/25)。对照对象为仓库固定的 DeepSeek Harness `38a6a5c9`。两项修复均在宿主侧完成，保持原版前端和现有存储格式。

## #24　重启后未打开的会话丢失标题

两个普通会话和一个分叉会话的检查点中都有标题。重启 Web 后，列表逐行记录 `SessionLogOffset ... got [object Set]` 并省略投影。点击会话会切换到实时投影，所以标题又能显示。

[原版列表](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/api/session-controller/src/list.ts#L323) 按 `(header, keys)` 读取，[迁移中的历史读取](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/api/session-controller/src/history/controller.ts#L84) 只传 `header`。Python 启动时却挂载了要求第二个参数为继承事件数的旧实现。原有对照脚本直接构造了正确实现，漏掉了实际装配错误。

- [启动注册表](../../dsh/boot/plugin_registry_current.py) 和两份对照脚本现在通过同一路径解析插件。[缓存](../../dsh/session/projection_cache_current.py) 遵循[原版读取规则](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/session/session-projection-cache/src/index.ts#L162-L207)，列表只核对会话标识、格式版本、创建时间、工作目录和分叉标记。旧格式只允许提取同一会话的兼容标题。返回的序号是实际提供的投影行中的最小值。
- 恢复会话状态仍须核对实际继承事件数。复现中的分叉继承了 7 个事件，填入固定值 0 会错过该检查点。没有有效检查点时维持原有回退，不为列表或补全扫描整份日志。
- [会话引用补全](../../dsh/context/session_reference_current.py) 按[原版](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/context/session-reference/src/index.ts#L244-L268) 一次取得已打开的会话。实时投影优先，其余读取缓存中的标题和子代理标签。二者都能用于检索，显示和插入引用时优先使用子代理标签。

## #25　Playwright MCP 能列出 23 个工具，注册数为 0

用 `@playwright/mcp@0.0.77-alpha-2026-07-09` 和 stdio 复现。初始化和发现成功，23 份输入声明都带有 `$schema`。Python 的内置工具校验只接受 JSON Schema 子集，第一份声明便触发注册回滚，连接最终进入 `failed / gave-up`。

[原版 MCP 桥接](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/mcp/mcp-client/src/tools.ts#L251-L266) 将完整输入声明交给工具层，[注册器](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/core/tools/src/index.ts#L128-L136) 在此处检查输出声明。用同一批真实声明运行原版和 Python 注册器，全部 23 份模型参数定义逐项相同。

- [MCP 桥接](../../dsh/mcp/tools.py) 保留原始声明。内置子集可处理的输入沿用原有路径。超出子集时，[工具执行层](../../dsh/core/tools.py) 先检查无损 JSON 对象，再于发送前调用随包提供的 SDK 校验器。保留数值范围、键名限制、额外字段类型和引用。无效参数返回 `INVALID_ARGS`，无法编译的声明只影响该工具的调用。内置工具和输出声明的限制保持不变。
- 同一连接按需启动一个校验进程。[输入校验缓存](../../scripts/native/mcp-validator/entry.ts) 按完整声明区分，最多保留 16 个编译结果。不同工具、刷新前后的声明以及输出可以复用同一个 `$id` 而互不覆盖。调用取消后停止派发，进程异常退出后下一次调用可重新启动，连接关闭时回收进程。
- [调用适配器](../../dsh/mcp/tools_current.py) 按[原版调用方式](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/mcp/mcp-client/src/tools.ts#L145-L159) 传递注册时的工具声明。独立刷新 SDK 列表不会让旧工具使用新请求头或新输出约束。已注册工具遇到请求头过期时直接返回错误，重新同步后再切换。未指定声明的 SDK 调用仍保留一次刷新重试。

## 定向验证

- [真实 Web 两次启动](../../tests/test_rc022_coordinated_installation.py)、[历史和迁移读取](../../tests/test_rc022_history_reads.py)、[会话摘要](../../tests/test_rc022_session_summary.py) 和[引用补全](../../tests/test_session_reference_current.py) 覆盖分叉、旧格式、缓存失效、实时优先及无日志打开。Edge 和 Chromium 108 均在点击任何会话前显示三个标题，含中文及分叉标题，此时已打开会话和 Agent 数量均为 0。
- [MCP 输入回归](../../tests/test_rc022_mcp_input.py) 覆盖约束、错误隔离、脱敏、HTTP 声明切换、取消和进程回收。通过 Web 设置接口添加真实 Playwright 服务后，探测、重启服务和重启 Web 都得到 23 个工具。移除配置后对应注册数为 0。
- Windows 11 x64 的 Python 3.8.10 x86 和 x64 均验证了 23 份输入声明、DeepSeek 两种请求序列化及 Python 和 TypeScript 工具声明生成。未调用付费模型。校验器由[现有构建脚本](../../scripts/build_mcp_validator.mjs) 生成，运行时沿用随包的 QuickJS。

## Windows 7 SP1 上的 Portable 对照

2026-12-19 在 Docker 中启动 Windows 7 Ultimate SP1 x64（6.1.7601，PowerShell 2.0）。从干净的 [`d5aade3e`](https://github.com/czh869452912/deepseek-harness-win7/commit/d5aade3ee93a4b226f146cf61ffba61fa927fd21) 分别构建 x64 和 x86 Portable，在来宾中校验 ZIP、解压并使用包内的 Python 3.8.10 和 Chromium 108。x86 通过 WOW64 运行。以下为两项问题的定向验证，未覆盖物理机、32 位操作系统或完整发行门禁，也未发布新版本。

### 原数据升级

用[已发布的 v0.2.2-r3](https://github.com/czh869452912/deepseek-harness-win7/releases/tag/v0.2.2-r3) x64 保存两个普通会话、一个继承 7 个事件的分叉会话和一个 Playwright MCP 配置。关闭旧版后，让修复版 x64 直接读取同一个 `DSH_HOME`。下表中的两次启动使用同一个系统环境和同一份外部 MCP 服务。

| 检查 | 旧版 | 修复版 |
| --- | --- | --- |
| 通过 `dsh-web.bat` 重启，打开会话前查看侧栏 | 三行均为 `Untitled`，记录三次 `SessionLogOffset` 错误 | 显示“项目笔记”、`Forked plan`、`Review minutes`，没有投影警告 |
| 列表排序时间 | 两个普通会话的 `updatedAt` 回退 | 三个值均与首次保存时相同 |
| 真实 stdio 连接 | SDK 发现 23 个工具，注册 0 个，因 `parameters.$schema` 进入 `failed / gave-up` | 自动连接并注册 23 个，成功调用 `browser_tabs` 和 `browser_close` |

升级前后，数据目录内 14 个文件的 SHA-256 逐一相同，涵盖三份压缩会话日志、三份投影缓存及 Web 设置。未重建缓存或重新添加服务器。

### 两种架构的独立验证

- 在原始 SP1 环境（含 KB3063858）中，两个包都通过了 Web 批处理启动、浏览器侧栏检查、Ctrl+C 退出和再次启动。冷启动列表和引用补全均返回三个标题，`sessionPersistence.open` 调用、已挂载会话和已激活 Agent 均为 0。回放真实声明时，两个包都编译了全部 23 份输入，并保留了两种请求格式的参数定义。
- 外部 Node 进程在该基盘上启动失败，缺少 `ADVAPI32.dll!EventSetInformation`。仅在禁止外网转发的临时写入层安装[微软 KB3080149](https://support.microsoft.com/en-us/servicing/os/windows/2019/11/update-for-customer-experience-and-diagnostic-telemetry) 并重启后，该导出可用。旧版对照和真实 MCP 调用均在此环境完成。测试结束后已移除容器和写入层，基盘 SHA-256 未变。
- 真实服务为 `@playwright/mcp@0.0.77-alpha-2026-07-09`。两个包分别连接 [Win7 社区版 Node 22.24.0](https://github.com/DeftKing/nodejs-win7/releases/tag/v22.24.0) x64 和同位数的官方 Node 18.18.2。后者只在测试子进程中设置 [`NODE_SKIP_PLATFORM_CHECK=1`](https://github.com/nodejs/node/blob/v18.18.2/src/node_main.cc)。这两种运行时均由测试提供。另测的官方 Node 18.20.8 和社区版 18.20.2 在运行该 CLI 的 `--version` 时仍以 `0xc000001d` 退出。
- 四组实测均通过 Web 设置添加服务、探测、重启服务和重启 Web。每组的三次连接均注册 23 个工具，输入声明逐项等于原版。浏览器导航、快照、点击、截图与关闭均成功。三种无效参数均在本地被拒绝，删除服务后无残留工具。

### 验证包标识

| ZIP | 提交 | SHA-256 |
| --- | --- | --- |
| 已发布 x64 | `6ab6a66f` | `91717994942a560181e030ef0858ac1d68f30ffdfb2ead7c79dc96105c1dae2a` |
| 本地测试 x64 | `d5aade3e` | `5b31c352f309814a0cd768c09d9f0058b910c72b43d4b6aa116adfd090812a3b` |
| 本地测试 x86 | `d5aade3e` | `7f194f5247fac88daca7d235b7f7c5951d840dc8677d054a5e7aff88a173dec4` |
