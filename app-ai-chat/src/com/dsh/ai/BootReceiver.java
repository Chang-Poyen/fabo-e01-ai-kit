package com.dsh.ai;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        if (!Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())) return;
        // 只启动服务，等面罩拉下再切到前台
        c.startService(new Intent(c, KioskService.class));
    }
}
