#!/usr/bin/env python3
"""在本地 VMware Ubuntu 虚拟机上跑命令（paramiko，免交互）。

用法：
  python tools/vmssh.py "uname -a"
  python tools/vmssh.py --put 本地文件 /tmp/远端文件
  python tools/vmssh.py --get /tmp/远端文件 本地文件
  echo "多行脚本" | python tools/vmssh.py -

凭据从环境变量读，缺省用本机这台 VM 的值：
  VM_HOST=192.168.x.x  VM_USER=<user>  VM_PASS=<password>
"""
import os
import sys
import time

import paramiko

HOST = os.environ.get("VM_HOST", "192.168.X.62")
USER = os.environ.get("VM_USER", "tomid")
PASS = os.environ.get("VM_PASS", "")
if not PASS:
    sys.exit("请设置 VM_PASS 环境变量（VM 密码）")
PORT = int(os.environ.get("VM_PORT", "22"))


def connect():
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, port=PORT, username=USER, password=PASS, timeout=10,
              banner_timeout=15, auth_timeout=15, look_for_keys=False,
              allow_agent=False)
    return c


def run(cmd, timeout=900):
    c = connect()
    try:
        _, out, err = c.exec_command(cmd, timeout=timeout, get_pty=False)
        o = out.read().decode("utf-8", "replace")
        e = err.read().decode("utf-8", "replace")
        rc = out.channel.recv_exit_status()
        sys.stdout.write(o)
        if e:
            sys.stderr.write(e)
        return rc
    finally:
        c.close()


def put_file(local, remote):
    """用 exec_command + stdin 传文件（不依赖 SFTP 子系统，chroot 也能用）。"""
    data = open(local, "rb").read()
    c = connect()
    try:
        chan = c.get_transport().open_session()
        chan.exec_command(f"cat > {remote}")
        chan.sendall(data)
        chan.shutdown_write()
        rc = chan.recv_exit_status()
        print(f"put {local} -> {remote} ({len(data)} bytes, rc={rc})")
        return rc
    finally:
        c.close()


def get_file(remote, local):
    """流式取回：cat 的输出按块写盘（11 GB 的镜像不能整块读进内存）。"""
    c = connect()
    try:
        _, out, err = c.exec_command(f"cat {remote}")
        chan = out.channel
        got = 0
        t0 = time.time()
        with open(local, "wb") as f:
            while True:
                buf = chan.recv(1 << 20)
                if not buf:
                    break
                f.write(buf)
                got += len(buf)
                if got % (256 << 20) == 0:
                    rate = got / max(time.time() - t0, 0.001) / (1 << 20)
                    print(f"  {got / (1 << 20):.0f} MiB  {rate:.1f} MiB/s", flush=True)
        rc = chan.recv_exit_status()
        print(f"get {remote} -> {local} ({got} bytes, rc={rc})")
        return rc
    finally:
        c.close()


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    if args[0] == "-":
        return run(sys.stdin.read())
    if args[0] == "--put":
        return put_file(args[1], args[2])
    if args[0] == "--get":
        return get_file(args[1], args[2])
    return run(" ".join(args))


if __name__ == "__main__":
    sys.exit(main())
