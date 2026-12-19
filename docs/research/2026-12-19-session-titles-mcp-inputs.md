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
- 本轮为源码定向回归。未在 Windows 7 实机或新解压的 Portable 上验收，未执行完整发行门禁。
