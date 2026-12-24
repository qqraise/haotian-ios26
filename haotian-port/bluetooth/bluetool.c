/*
 * bluetool: com.apple.BlueTool 的开源占位服务（S3.2）。
 *
 * 原厂 bluetoothd 启动时会向 com.apple.BlueTool 查芯片就绪状态与厂商 ID。
 * 本工具被单独的 LaunchDaemon plist 注册为该 MachService 后被调起：
 * 轮询内核 sysctl kern.annibale.bt_ready（annibale_bt_ios.c 首次 serve 后置 1），
 * 若 kern.annibale.bt_ended 先置 1（bring-up 已放弃）则立即失败；
 * 最长等 40 秒，就绪后返回 result=0、manufacturer=15（Qualcomm）。
 *
 * 这是最小可读实现（普通 POSIX/XPC 风格的命令行核心 + sysctl 轮询），
 * 供用户态 CI 编译成 MachService 代理；本机未随内核编译，勿提交其二进制。
 * 编译（macOS）：cc -O2 -Wall -Wextra -o bluetool bluetool.c，随后由
 * LaunchDaemon plist 以 Label=com.apple.BlueTool 注册（MachServices 指向本服务）。
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

static int
sysctl_int(const char *name)
{
	int value = 0;
	size_t size = sizeof(value);

	if (sysctlbyname(name, &value, &size, NULL, 0) != 0) {
		return 0;
	}
	return value;
}

int
main(int argc, char **argv)
{
	/* 缺省等 40 秒（与 bluetoothd 的 POSIX H4 传输打开等待一致）；
	 * 第一个参数可给一个较短的等待秒数，只为便于主机测试，实机不要传。 */
	int wait_seconds = 40;

	if (argc > 1) {
		wait_seconds = atoi(argv[1]);
		if (wait_seconds < 0) {
			wait_seconds = 0;
		}
	}
	for (int waited = 0; waited <= wait_seconds * 10; waited++) {
		if (sysctl_int("kern.annibale.bt_ready")) {
			printf("result=0 manufacturer=15\n");
			return 0;
		}
		if (sysctl_int("kern.annibale.bt_ended")) {
			break;
		}
		usleep(100 * 1000);
	}
	printf("result=1 manufacturer=0\n");
	return 1;
}
