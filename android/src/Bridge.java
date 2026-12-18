package ru.altlinux.phonewake;

import android.content.*;
import android.content.pm.PackageManager;
import android.os.*;
import java.util.concurrent.*;
import rikka.shizuku.Shizuku;

final class Bridge {
    static boolean permitted() {
        try {
            return Shizuku.pingBinder() && Shizuku.getVersion() >= 13 && Shizuku.getUid() == 2000 &&
                Shizuku.checkSelfPermission() == PackageManager.PERMISSION_GRANTED;
        } catch (RuntimeException unavailable) {
            return false;
        }
    }

    static boolean start(Context context) {
        if (!permitted()) return false;
        Shizuku.UserServiceArgs args = new Shizuku.UserServiceArgs(
            new ComponentName(context, HotspotService.class))
            .daemon(false).processNameSuffix("hotspot").version(4);
        ArrayBlockingQueue<IBinder> ready = new ArrayBlockingQueue<>(1);
        ServiceConnection connection = new ServiceConnection() {
            @Override public void onServiceConnected(ComponentName name, IBinder binder) {
                if (binder != null) ready.offer(binder);
            }
            @Override public void onServiceDisconnected(ComponentName name) {}
        };
        Parcel data = Parcel.obtain(), reply = Parcel.obtain();
        try {
            Shizuku.bindUserService(args, connection);
            IBinder service = ready.poll(3, TimeUnit.SECONDS);
            if (service == null || !permitted()) return false;
            data.writeInterfaceToken(HotspotService.NAME);
            if (!service.transact(HotspotService.ENABLE, data, reply, 0)) return false;
            reply.readException();
            return reply.readInt() == 1;
        } catch (InterruptedException stopped) {
            Thread.currentThread().interrupt();
            return false;
        } catch (RemoteException | RuntimeException error) {
            return false;
        } finally {
            data.recycle();
            reply.recycle();
            try { Shizuku.unbindUserService(args, connection, true); }
            catch (RuntimeException unavailable) { /* manager stopped */ }
        }
    }
}
