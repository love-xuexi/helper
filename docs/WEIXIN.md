# 微信 ClawBot 私聊

本机独立运行 app.weixin，参考 [腾讯微信渠道插件](https://github.com/Tencent/openclaw-weixin) 2.4.10 的 iLink 协议直接收发文本。无需安装 OpenClaw 或开放公网端口。该桥接由本项目维护，微信协议变化可能需要更新。

## 启停

1. 先启动 start-windows.bat，确认 127.0.0.1:9983 可用。首次安装依赖需要 Windows、含 Tk 的 Python 3.12、qrcode 与 pywin32。
2. 双击 start-weixin.bat。首次扫码确认，若弹出验证码框仅在本机填写。后续同一 Windows 用户可复用凭证。电脑需保持联网和运行。
3. 在本人微信 ClawBot 私聊发送 /help。只回应绑定返回的本人 ID，忽略其他用户、群消息、重复消息及缺少上下文的消息。
4. 双击 stop-weixin.bat 停止桥接，再按需停止主服务。解绑请在微信管理 ClawBot。登录失效或更换账号时先停止，再运行 start-weixin.bat --login。

## 消息

|发送|效果|
|---|---|
|普通文字|默认调用 /api/chat，检索 paper 与 aiops|
|/agent 问题|单次调用 /api/aiops 的 multi_agent 模式，只回复最后报告|
|/agent|后续使用多 Agent，是否搜索由 Agent 决定|
|/rag 或 /rag 问题|切回双库或单次双库提问|
|/new|更换会话 ID，保留当前模式，不删除历史|
|/help|显示命令|

两种模式使用不同会话 ID。文本按 1500 字符分段，串行处理。最近 200 个消息 ID 在执行前持久化以防重复操作，若网络中断导致未收到回答，请重新发一条消息。

## 数据边界

绑定令牌、本人 ID、会话状态和轮询游标存于 data/weixin/session.bin，通过 Windows DPAPI 按用户加密，整个目录已忽略。勿共享此文件。问题与命中片段会按主服务配置发给模型，搜索词可能发送至 Tavily、Exa 或 Parallel。项目原有会话库、聊天历史与服务日志可能保留问题及回答，微信会话并非独立访问控制的私密存储。请仅在可信的个人环境运行。
