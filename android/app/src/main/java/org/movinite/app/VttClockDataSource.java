package org.movinite.app;

import android.net.Uri;
import androidx.annotation.Nullable;
import androidx.media3.common.C;
import androidx.media3.common.util.UnstableApi;
import androidx.media3.datasource.DataSource;
import androidx.media3.datasource.DataSpec;
import androidx.media3.datasource.TransferListener;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.List;
import java.util.Map;

/** Rewrites a fetched WebVTT so cue times use the current {@link StreamClock} base. */
@UnstableApi
final class VttClockDataSource implements DataSource {
    private final DataSource inner;
    private final StreamClock clock;
    private final CaptionTiming timing;
    private byte[] buf;
    private int pos;
    private Uri uri;

    VttClockDataSource(DataSource inner, StreamClock clock, CaptionTiming timing) {
        this.inner = inner;
        this.clock = clock;
        this.timing = timing;
    }

    @Override public void addTransferListener(TransferListener listener) {
        inner.addTransferListener(listener);
    }

    @Override public long open(DataSpec dataSpec) throws IOException {
        uri = dataSpec.uri;
        if (!isVtt(uri)) {
            buf = null;
            return inner.open(dataSpec);
        }
        inner.open(dataSpec);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] tmp = new byte[8192];
        int n;
        try {
            while ((n = inner.read(tmp, 0, tmp.length)) != C.RESULT_END_OF_INPUT) {
                out.write(tmp, 0, n);
            }
        } finally {
            inner.close();
        }
        long shift = clock.baseMs();
            if (timing != null) shift = timing.shiftMs(shift);
            String text = CaptionOffset.shiftVtt(new String(out.toByteArray(), StandardCharsets.UTF_8), shift);
        buf = text.getBytes(StandardCharsets.UTF_8);
        pos = 0;
        return buf.length;
    }

    @Override public int read(byte[] buffer, int offset, int length) throws IOException {
        if (buf == null) return inner.read(buffer, offset, length);
        if (pos >= buf.length) return C.RESULT_END_OF_INPUT;
        int n = Math.min(length, buf.length - pos);
        System.arraycopy(buf, pos, buffer, offset, n);
        pos += n;
        return n;
    }

    @Override @Nullable public Uri getUri() { return buf != null ? uri : inner.getUri(); }

    @Override public Map<String, List<String>> getResponseHeaders() {
        return buf != null ? Collections.emptyMap() : inner.getResponseHeaders();
    }

    @Override public void close() throws IOException {
        buf = null;
        inner.close();
    }

    static boolean isVtt(Uri uri) {
        return uri != null && isVttPath(uri.getPath());
    }

    static boolean isVttPath(String path) {
        return path != null && path.endsWith(".vtt");
    }

    static final class Factory implements DataSource.Factory {
        private final DataSource.Factory inner;
        private final StreamClock clock;
        private final CaptionTiming timing;
        Factory(DataSource.Factory inner, StreamClock clock, CaptionTiming timing) {
            this.inner = inner;
            this.clock = clock;
            this.timing = timing;
        }
        Factory(DataSource.Factory inner, StreamClock clock) {
            this(inner, clock, null);
        }
        @Override public DataSource createDataSource() {
            return new VttClockDataSource(inner.createDataSource(), clock, timing);
        }
    }
}
