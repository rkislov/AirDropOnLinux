package ru.altlinux.phonewake;

import android.content.Context;
import android.os.*;

// Private Shizuku UserService. No arguments, commands, or arbitrary IPC forwarding.
public final class HotspotService extends Binder {
    static final String NAME = "ru.altlinux.phonewake.HotspotService";
    static final int ENABLE = IBinder.FIRST_CALL_TRANSACTION;
    private final Context context;

    public HotspotService(Context context) {
        this.context = context;
    }

    // createPackageContext inherits the caller app's attribution on AOSP. Construct
    // a fresh context for the user service's actual UID, or fail closed.
    private Context serviceContext(String ownerName) throws ReflectiveOperationException,
            android.content.pm.PackageManager.NameNotFoundException {
        Context owner = context.createPackageContext(ownerName, 0);
        if (!ownerName.equals(owner.getOpPackageName())) {
            Class<?> thread = Class.forName("android.app.ActivityThread");
            Class<?> impl = Class.forName("android.app.ContextImpl");
            java.lang.reflect.Field info = impl.getDeclaredField("mPackageInfo");
            info.setAccessible(true);
            java.lang.reflect.Method create = impl.getDeclaredMethod("createAppContext",
                thread, info.getType());
            create.setAccessible(true);
            owner = (Context) create.invoke(null, thread.getMethod("currentActivityThread").invoke(null),
                info.get(owner));
        }
        if (!ownerName.equals(owner.getOpPackageName()) ||
                owner.getApplicationInfo().uid != android.os.Process.myUid())
            throw new SecurityException("Service identity mismatch");
        return owner;
    }

    @Override protected boolean onTransact(int code, Parcel data, Parcel reply, int flags)
            throws RemoteException {
        if (code == 16777115) {
            System.exit(0);
            return true;
        }
        if (code != ENABLE) return super.onTransact(code, data, reply, flags);
        data.enforceInterface(NAME);
        if (Binder.getCallingUid() != context.getApplicationInfo().uid)
            throw new SecurityException("Only Phone Link may request tethering");
        boolean started = false;
        // The user service runs under its own OS identity, not the APK's UID.
        int uid = android.os.Process.myUid();
        String[] owners = context.getPackageManager().getPackagesForUid(uid);
        if (uid == 2000 && owners != null && owners.length == 1) {
            try {
                started = Receiver.SystemHotspot.start(serviceContext(owners[0]));
            } catch (android.content.pm.PackageManager.NameNotFoundException |
                     ReflectiveOperationException | RuntimeException | LinkageError unavailable) {
                // Older Android builds may not provide the same service APIs.
                started = false;
            }
        }
        reply.writeNoException();
        reply.writeInt(started ? 1 : 0);
        return true;
    }
}
