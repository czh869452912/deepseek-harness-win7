# 会话恢复与文件监听对齐记录

2026-12-14。上游基线为 [38a6a5c965](https://github.com/deepseek-ai/deepseek-harness/tree/38a6a5c965aa99ab525161efb7cc5cf1fe62fced)，移植版起点为 `7a62df52`。以下项目在工作区完成定向验证，未修改迁移验收状态。GitHub Issue 的关闭和发行状态单独跟踪。

## 已处理

| 追踪项 | 上游依据与差异 | 修复及回归范围 |
|---|---|---|
| [#20](https://github.com/czh869452912/deepseek-harness-win7/issues/20) | [工具配对](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/compaction/compaction/src/tool-pairing.ts) 和 [裁剪器](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/compaction/compaction-tool-result-pruner/src/index.ts#L136-L143) 通过 eventAt 取事件。Python 列表拒绝值为整数的 float | 由 Session 负责索引转换。按会话弱引用保存每个切点的平衡状态，追加只计算尾部，替换代次变化或节点缩短时重建。缺失、错序和孤立结果拒绝写入缓存。覆盖重载后手动压缩、溢出裁剪和压缩提交 |
| [#21](https://github.com/czh869452912/deepseek-harness-win7/issues/21) | [pi-ai 回放](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/llm/llm-pi-ai/src/replay.ts#L129) 用 JS 严格相等检查数字 | 复用 JS 比较函数，接受 2 和 2.0。保留非数字、未知版本的降级逻辑。检查请求中 reasoning_content、content 各自的内容。保留原 JSON 数字解码和日志格式 |
| 数字语义扩查 | 沿 surface.nodes、事件引用、切片起点及版本检查追踪读取方 | 调整自动审查快照、目标工具与兼容目标记录、命令结果及不变量、兼容分叉与分页、摘要输入、旧计量和指令读取。命令引用用 SessionSeq 拒绝负零、布尔、非整数和越界数字。[命令基线](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/interaction/commands/src/index.ts#L237-L246) |
| [#22](https://github.com/czh869452912/deepseek-harness-win7/issues/22) | [原版 Chokidar 配置](https://github.com/deepseek-ai/deepseek-harness/blob/38a6a5c965aa99ab525161efb7cc5cf1fe62fced/packages/credentials/credentials-local/src/index.ts#L595-L632) 中的 10ms 只用于变更后的写入稳定检查 | [目录通知](../../dsh/util/directory_watch.py) 在 Windows 上使用 [ReadDirectoryChangesW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-readdirectorychangesw) 监听父目录，筛选文件名，保留就绪补读和串行更新。卸载请求 [CancelIoEx](https://learn.microsoft.com/en-us/windows/win32/api/ioapiset/nf-ioapiset-cancelioex) 后等待读取完成再释放句柄 |
| [#17](https://github.com/czh869452912/deepseek-harness-win7/issues/17) 的 Host 监听部分 | Settings、FS、HMR 各有独立的定时检查 | 复用 Windows 通知。Settings 和凭据降级间隔 500ms，FS 100ms。HMR 按目录共享订阅，保留 2 秒补扫以覆盖链接到树外的文件。显式轮询、监听不可用或仍有待确认写入时以 50ms 检查，保留同时间戳内容比对 |

## 验证及边界

- [会话测试](../../tests/test_restored_session_alignment.py) 用 v4 JSONL 编码和扫描恢复真实 Session。摘要使用本地确定性响应，未调用付费模型。[监听测试](../../tests/test_directory_watch_alignment.py) 覆盖无关文件、同时间戳替换、删除、降级、递归和反复释放。
- Windows 11 x64、Python 3.8.10。不同阶段定向运行的成功报告合计覆盖 873 个去重测试用例，包含会话、命令、pi-ai、凭据、Settings、FS、HMR 和直接消费者。早期 HMR 在无事件循环下初始化失败及测试摘要格式错误均已修正并复测。各轮独立记录，未执行统一发布门禁。
- 1,000 节点连续查询最后一个切点 100 次，事件读取从 100,000 次降为 1,000 次。与原版同场景读取计数一致。默认凭据监听器独立进程空闲 2.005 秒读取 0 次，进程 CPU 样本为单核 0.0%，一次外部更新约 116ms 后生效，读取一次。短样本不代表整机长期 CPU。
- Windows 适配使用通知静默窗口合并写入，默认 100ms，正值最小等待 32ms，零值不等待。Chokidar 的写入稳定判定与此实现存在时序差异。每个原生订阅持有一个读取线程。基线测试和本机结果无法证明所有文件系统或大规模订阅表现。

## 下一次发行验证

- [ ] 在 Win7 SP1 x86 和 x64 实际解压包上，复测外部写入、原子替换、监听失败、热重载、退出及句柄和线程回收。
- [ ] 延续 #17 的 Host 长时采样，分别记录 Web 与 Desktop 的进程 CPU、文件读取及大量目录订阅时的资源上限。
- [ ] 在冻结候选上按仓库发布流程执行完整门禁，包含真实历史会话重载及两种压缩路径的复验。
