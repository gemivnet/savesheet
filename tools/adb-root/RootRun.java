import android.os.IBinder;
import android.os.Parcel;

/** Runs one command through the vendor PServerBinder service (root on Retroid/AYN firmware). */
public class RootRun {
    public static void main(String[] args) throws Exception {
        IBinder b = (IBinder) Class.forName("android.os.ServiceManager")
            .getDeclaredMethod("getService", String.class).invoke(null, "PServerBinder");
        if (b == null) { System.err.println("PServerBinder not available"); System.exit(3); }
        Parcel data = Parcel.obtain(), reply = Parcel.obtain();
        data.writeStringArray(new String[] {args[0], "1"});
        if (!b.transact(0, data, reply, 0)) { System.err.println("transact refused"); System.exit(4); }
        byte[] out = reply.createByteArray();
        if (out != null) { System.out.write(out); System.out.flush(); }
        System.exit(0);
    }
}
