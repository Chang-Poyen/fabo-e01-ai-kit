    .syntax unified
    .arm
    .text
    .global _start
@
@ uidrun — setgid/setuid 到目標 app uid，然後 exec sh -c "<命令>"
@ 這台機器人的 root 沒有 CAP_DAC_OVERRIDE，只有 CAP_SETUID/CAP_SETGID，
@ 所以要用 app 自己的 uid 才能讀寫 /data/data/<pkg>。
@
@ 編譯：見 build-uidrun.sh（clang -target armv7-linux-androideabi + build-tools 的 lld）
@ 用法：uidrun 'ls -la /data/data/com.efrobot.robot.services'
@
_start:
    mov r4, sp                 @ [sp]=argc [sp+4]=argv[0] [sp+8]=argv[1]=要執行的命令
    mov r7, #214               @ setgid(10060) 先降 gid
    ldr r0, =10060
    svc #0
    mov r7, #213               @ setuid(10060)
    ldr r0, =10060
    svc #0
    ldr r3, [r4, #8]           @ cmd = argv[1]
    ldr r0, =sh_str
    ldr r1, =args
    str r0, [r1]               @ argv[0] = "sh"
    ldr r0, =c_str
    str r0, [r1, #4]           @ argv[1] = "-c"
    str r3, [r1, #8]           @ argv[2] = cmd
    mov r0, #0
    str r0, [r1, #12]          @ argv[3] = NULL
    ldr r0, =sh_str            @ execve("/system/bin/sh", argv, NULL)
    mov r2, #0
    mov r7, #11
    svc #0
    mov r7, #1                 @ exit(127)（execve 失敗時）
    mov r0, #127
    svc #0

    .data
    .align 2
args:   .word 0, 0, 0, 0
sh_str: .asciz "/system/bin/sh"
c_str:  .asciz "-c"
