package com.wick.trader;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** The next look at the market is due. */
public final class Alarm extends BroadcastReceiver {
    @Override
    public void onReceive(Context c, Intent i) {
        TradeService.fromReceiver(this, c);
    }
}
