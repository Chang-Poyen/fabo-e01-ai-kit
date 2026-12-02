package com.dsh.voice;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class BootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent i) {
        if (Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())) {
            Intent t = new Intent(c, MainActivity.class);
            t.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            c.startActivity(t);
        }
    }
}
