    .syntax unified
    .arm
    .text
    .global _start
@
@ asuid — 以任意 uid 執行命令（Android 4.4 / Fabo-E01）
@   root 只有 CAP_SETUID/CAP_SETGID，沒有 CAP_DAC_OVERRIDE；
@   要動 /data/system 或呼叫 pm disable 需要 uid 1000(system)。
@
@ 用法：asuid <uid> "<命令>"
@   asuid 1000 'pm disable com.softwinner.update'
@   asuid 10060 'ls -la /data/data/com.efrobot.robot.services'
@
_start:
    mov r4, sp
@ --- atoi(argv[1]) ---
    ldr r5, [r4, #8]           @ argv[1] = uid 字符串
    mov r6, #0
_atoi:
    ldrb r0, [r5], #1
    cmp r0, #48
    blt _atoi_done
    cmp r0, #57
    bgt _atoi_done
    sub r0, r0, #48
    mov r1, #10
    mul r6, r6, r1
    add r6, r6, r0
    b _atoi
_atoi_done:
@ --- setgid / setuid ---
    mov r7, #214
    mov r0, r6
    svc #0
    mov r7, #213
    mov r0, r6
    svc #0
@ --- execve("/system/bin/sh", {"sh","-c",argv[2],0}, 0) ---
    ldr r3, [r4, #12]          @ argv[2] = 命令
    ldr r0, =sh_str
    ldr r1, =args
    str r0, [r1]
    ldr r0, =c_str
    str r0, [r1, #4]
    str r3, [r1, #8]
    mov r0, #0
    str r0, [r1, #12]
    ldr r0, =sh_str
    mov r2, #0
    mov r7, #11
    svc #0
    mov r7, #1
    mov r0, #127
    svc #0

    .data
    .align 2
args:   .word 0, 0, 0, 0
sh_str: .asciz "/system/bin/sh"
c_str:  .asciz "-c"
