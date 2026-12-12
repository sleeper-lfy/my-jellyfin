package net.lumen.media;

import java.util.ArrayList;
import java.util.Locale;
import org.videolan.libvlc.Media;

/** Choose the demuxer and clock lead before VLC opens the media. */
enum PlaybackInput {
    STANDARD(null),
    SEAMLESS_FILE(null),
    NATIVE_FILE(null),
    AVFORMAT_FILE(":demux=avformat,any"),
    // Older library servers may send the episode title without the file extension.
    UNNAMED_FILE(":demux=mkv,avformat,any");

    private static final int FILE_CACHE_MS = 40;
    final String demuxOption;
    PlaybackInput(String demuxOption) { this.demuxOption = demuxOption; }

    static PlaybackInput forSource(String name, String mime, boolean knownFile) {
        int dot = name.lastIndexOf('.');
        String extension = dot < 0 ? "" : name.substring(dot + 1).toLowerCase(Locale.ROOT);
        if (extension.equals("m3u8") || extension.equals("mpd") || mime.contains("mpegurl")
                || mime.equals("application/dash+xml")) return STANDARD;
        if (extension.equals("mkv") || mime.equals("video/x-matroska") || mime.equals("application/x-matroska")) return NATIVE_FILE;
        if (mime.equals("video/mp4") || mime.equals("application/mp4") || mime.equals("video/webm") || mime.equals("video/quicktime")
                || mime.equals("video/3gpp") || mime.equals("video/3gpp2")) return AVFORMAT_FILE;
        return switch (extension) {
            case "mp4", "m4v", "mov", "3gp", "3g2", "webm", "f4v" -> AVFORMAT_FILE;
            case "ts", "mts", "m2ts", "m2t" -> knownFile ? NATIVE_FILE : STANDARD;
            case "avi", "mpeg", "mpg", "wmv", "asf", "flv", "vob", "rm", "rmvb", "ogv",
                    "divx", "m2v", "h264", "h265", "hevc" -> NATIVE_FILE;
            default -> knownFile ? UNNAMED_FILE : STANDARD;
        };
    }

    PlaybackInput withPatchedClock(boolean available) {
        return available && this != STANDARD ? SEAMLESS_FILE : this;
    }

    ArrayList<String> vlcOptions() {
        ArrayList<String> options = new ArrayList<>();
        if (this == STANDARD || this == SEAMLESS_FILE) {
            options.add("--network-caching=1500");
        } else {
            // VLC 3 applies this presentation delay to timestamps when changing rate.
            // The HTTP stream's byte prefetch and the bridge read cache are independent.
            options.add("--network-caching=" + FILE_CACHE_MS);
            options.add("--file-caching=" + FILE_CACHE_MS);
        }
        if (this == SEAMLESS_FILE) options.add("--lumen-seamless-rate");
        if (this != STANDARD) {
            options.add("--audio-time-stretch");
            options.add("--scaletempo-stride=20");
            options.add("--scaletempo-search=6");
        }
        return options;
    }

    void configureMedia(Media media) {
        if (this == STANDARD || this == SEAMLESS_FILE) return;
        // The Android hardware decoder helper inserts its own 1500 ms media overrides
        // unless both options have already been set on this particular Media.
        media.addOption(":network-caching=" + FILE_CACHE_MS);
        media.addOption(":file-caching=" + FILE_CACHE_MS);
        if (demuxOption != null) media.addOption(demuxOption);
    }
}
