#!/usr/bin/env python3
"""一个最小可读的 sandbox demo。

目标不是做真正安全的生产级隔离，而是把执行层的核心思路讲清楚：

1. 先接收动作
2. 再做策略检查
3. 最后在受限条件下执行
4. 采集结构化结果
"""

from __future__ import annotations

import json
import shlex
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Sequence


@dataclass
class PolicyDecision:
    allowed: bool
    reason: str


@dataclass
class ExecutionResult:
    command: list[str]
    allowed: bool
    reason: str
    exit_code: int | None
    stdout: str
    stderr: str


class SandboxPolicy:
    """最小策略层。

    这里只演示两类边界：
    - 只允许执行白名单命令
    - 只允许在指定 workspace 目录中执行
    """

    def __init__(self, allowed_commands: Sequence[str], workspace_root: Path) -> None:
        self.allowed_commands = set(allowed_commands)
        self.workspace_root = workspace_root.resolve()

    def check(self, command: Sequence[str], workdir: Path) -> PolicyDecision:
        if not command:
            return PolicyDecision(False, "空命令不允许执行")

        binary = command[0]
        if binary not in self.allowed_commands:
            return PolicyDecision(False, f"命令 `{binary}` 不在白名单中")

        try:
            resolved_dir = workdir.resolve(strict=False)
            resolved_dir.relative_to(self.workspace_root)
        except ValueError:
            return PolicyDecision(False, "工作目录超出 sandbox 允许范围")

        return PolicyDecision(True, "允许执行")


class ShellRunner:
    """最小执行器。"""

    def __init__(self, policy: SandboxPolicy, timeout_seconds: int = 5) -> None:
        self.policy = policy
        self.timeout_seconds = timeout_seconds

    def run(self, command: Sequence[str], workdir: Path) -> ExecutionResult:
        decision = self.policy.check(command, workdir)
        if not decision.allowed:
            return ExecutionResult(
                command=list(command),
                allowed=False,
                reason=decision.reason,
                exit_code=None,
                stdout="",
                stderr="",
            )

        try:
            completed = subprocess.run(
                command,
                cwd=workdir,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                check=False,
            )
            return ExecutionResult(
                command=list(command),
                allowed=True,
                reason=decision.reason,
                exit_code=completed.returncode,
                stdout=completed.stdout,
                stderr=completed.stderr,
            )
        except subprocess.TimeoutExpired as exc:
            return ExecutionResult(
                command=list(command),
                allowed=True,
                reason=f"执行超时，超过 {self.timeout_seconds} 秒",
                exit_code=None,
                stdout=exc.stdout or "",
                stderr=exc.stderr or "",
            )


def print_result(title: str, result: ExecutionResult) -> None:
    print(f"\n=== {title} ===")
    print(json.dumps(asdict(result), ensure_ascii=False, indent=2))


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    workspace_root = project_root / "sandbox_workspace"
    workspace_root.mkdir(exist_ok=True)
    (workspace_root / "hello.txt").write_text("hello sandbox\n", encoding="utf-8")

    policy = SandboxPolicy(
        allowed_commands=["pwd", "ls", "cat"],
        workspace_root=workspace_root,
    )
    runner = ShellRunner(policy=policy, timeout_seconds=3)

    allowed_result = runner.run(["ls"], workspace_root)
    blocked_command_result = runner.run(["rm", "-rf", "."], workspace_root)
    blocked_path_result = runner.run(["pwd"], Path("/tmp"))
    file_read_result = runner.run(["cat", "hello.txt"], workspace_root)

    print("最小 sandbox demo")
    print(f"workspace_root = {workspace_root}")

    print_result("允许的命令", allowed_result)
    print_result("被命令白名单拦截", blocked_command_result)
    print_result("被目录边界拦截", blocked_path_result)
    print_result("允许读取 workspace 文件", file_read_result)


if __name__ == "__main__":
    main()
