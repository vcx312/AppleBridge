// Independent Java regression oracle reproducing ADTPro 2.1.0 CommsThread.java
// sendPacketWide() core; adapted to pure Java without transport/GUI dependencies.
// See the supplied ADTPro-Protocol-Source.txt, lines 2180-2241, 3745-3769.
import java.io.ByteArrayOutputStream;
import java.util.Base64;

public class ADTProWideOracle {
    static byte[] encode(byte[] buffer, int block) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        int blocksAtOnce = buffer.length / 512;
        byte check = (byte) 0xc1;
        out.write(0xc1);
        out.write((blocksAtOnce * 512) & 0xff);
        check ^= (byte) ((blocksAtOnce * 512) & 0xff);
        out.write(((blocksAtOnce * 512) >> 8) & 0xff);
        check ^= (byte) (((blocksAtOnce * 512) >> 8) & 0xff);
        out.write(0xd3);
        check ^= (byte) 0xd3;
        out.write(check & 0xff);
        out.write(block & 0xff);
        out.write(block >> 8);
        byte prev = 0;
        int bcOffset = 0;
        for (int pageCount = 0; pageCount < blocksAtOnce * 2; pageCount++) {
            int byteCount = 0;
            while (byteCount < 256) {
                byte newprev = buffer[bcOffset + byteCount];
                byte data = (byte)((newprev & 0xff) - (prev & 0xff));
                prev = newprev;
                out.write(data & 0xff);
                if ((data & 0xff) > 0) byteCount++;
                else {
                    while (byteCount < 256 && buffer[bcOffset + byteCount] == newprev) byteCount++;
                    out.write(byteCount & 0xff);
                }
            }
            bcOffset += byteCount;
        }
        int crc = 0;
        for (byte b : buffer) {
            crc ^= (b & 0xff) << 8;
            for (int i = 0; i < 8; i++)
                crc = (((crc & 0x8000) != 0) ? (crc << 1) ^ 0x1021 : crc << 1) & 0xffff;
        }
        out.write(crc & 0xff);
        out.write((crc >> 8) & 0xff);
        return out.toByteArray();
    }
    public static void main(String[] args) {
        int[] counts = {1, 2, 3, 7, 40};
        int[] seeds = {0, 1, 2, 3, 4};
        for (int count : counts) for (int seed : seeds) {
            byte[] buf = new byte[count * 512];
            java.util.Random rand = new java.util.Random(seed);
            rand.nextBytes(buf);
            for (int i = 0; i < buf.length; i++) {
                if (seed == 0) buf[i] = 0;
                if (seed == 1) buf[i] = (byte) 0xff;
                if (seed == 2) buf[i] = (byte) i;
                if (seed == 3) buf[i] = (byte)((i / 37) % 256);
            }
            byte[] packet = encode(buf, count == 40 ? 240 : 38);
            System.out.println(count + ":" + seed + ":" +
                Base64.getEncoder().encodeToString(buf) + ":" +
                Base64.getEncoder().encodeToString(packet));
        }
    }
}
