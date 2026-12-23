# 演播方案三

最新机制见同级 Shuku/live_video_temp/README.md。

externalClock.ts 普通播放与拖动使用单向 set-time。外部保持播放时钟和音轨，不等待画面回执。seek-confirm 为可选确认路径，暂停后以 confirm=true 和请求编号定位。普通缺少回执不会暂停。

场景可使用独立交互消息请求暂停与选择后跳转，仍有 token 关联的接受、拒绝、取消确认。这些属于操作确认，不是每帧确认。普通进度条表示外部请求位置。

场景自由实现。React 参考适配器合并普通时间目标，并只在明确请求确认时回复。协议为未冻结实验，没有承诺旧试验版本兼容。未实现完整能力检测、安全防护和手机性能基准。未部署正式网站。


启动时先读取工程快照。优先识别 storyboard.json，旧 live.json 保持可读。示例通过 prepare-storyboard.py 将四个 React 场景编入一个 Creator 兼容入口。音频和字幕可分别省略，控件按资源显示。
