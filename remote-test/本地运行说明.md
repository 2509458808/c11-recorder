# 账户密码版本地测试发布器

先升级服务器为 0.1.9。Windows 双击 run-local.cmd，输入服务器创建的车辆账户和密码（密码隐藏）。浏览器用同一账户密码登录。测试帧有明确标记，不是实车画面；不要与相同账户的实车同时上传。

Linux 在终端执行：

```bash
python3 remote-test/push_test_frames.py --url http://服务器IP:8888 --account car1 --ask-password --duration 300
```

网页观看才上传，隐藏/关闭最后一个网页后停止，无人观看只查需求。支持网页选择通道及 1/3/5/10/15/20 FPS。Ctrl+C 停止。401 检查账户密码，429 等待 60 秒。HTTP 不加密账户密码和画面。
