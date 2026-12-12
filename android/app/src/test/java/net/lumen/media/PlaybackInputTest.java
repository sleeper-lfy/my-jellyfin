package net.lumen.media;

import org.junit.Test;
import static org.junit.Assert.*;

public class PlaybackInputTest {
    @Test public void localAndNetworkMp4FilesUseTheSameClockAndDemuxer(){
        for(boolean local:new boolean[]{false,true}){
            assertSame(PlaybackInput.AVFORMAT_FILE,PlaybackInput.forSource("Clip.MP4","video/*",local));
            assertSame(PlaybackInput.AVFORMAT_FILE,PlaybackInput.forSource("provider title","video/mp4",local));
            assertSame(PlaybackInput.AVFORMAT_FILE,PlaybackInput.forSource("sample.webm","",local));
        }
        assertEquals(":demux=avformat,any",PlaybackInput.AVFORMAT_FILE.demuxOption);
        assertTrue(PlaybackInput.AVFORMAT_FILE.vlcOptions().contains("--file-caching=40"));
        assertTrue(PlaybackInput.AVFORMAT_FILE.vlcOptions().contains("--network-caching=40"));
        assertTrue(PlaybackInput.AVFORMAT_FILE.vlcOptions().contains("--audio-time-stretch"));
    }

    @Test public void filesKeepMatroskaSupportEvenWhenAnEpisodeTitleHasNoExtension(){
        assertSame(PlaybackInput.NATIVE_FILE,PlaybackInput.forSource("Episode.MKV","",true));
        assertSame(PlaybackInput.NATIVE_FILE,PlaybackInput.forSource("42","video/x-matroska",true));
        assertNull(PlaybackInput.NATIVE_FILE.demuxOption);
        assertEquals(":demux=mkv,avformat,any",PlaybackInput.forSource("第一集","",true).demuxOption);
    }

    @Test public void livePlaylistsAndUnidentifiedNetworkStreamsKeepStreamingBuffer(){
        assertSame(PlaybackInput.STANDARD,PlaybackInput.forSource("stream.m3u8","video/mp4",true));
        assertSame(PlaybackInput.STANDARD,PlaybackInput.forSource("watch","application/vnd.apple.mpegurl",false));
        assertSame(PlaybackInput.STANDARD,PlaybackInput.forSource("stream","application/dash+xml",false));
        assertSame(PlaybackInput.STANDARD,PlaybackInput.forSource("live.ts","video/mp2t",false));
        assertSame(PlaybackInput.STANDARD,PlaybackInput.forSource("watch","video/*",false));
        assertTrue(PlaybackInput.STANDARD.vlcOptions().contains("--network-caching=1500"));
        assertNull(PlaybackInput.STANDARD.demuxOption);
    }

    @Test public void patchedFilesKeepNativeSubtitleDemuxingAndStandardBuffering(){
        PlaybackInput mp4=PlaybackInput.forSource("captions.mp4","video/mp4",true);
        assertSame(mp4,mp4.withPatchedClock(false));
        PlaybackInput patched=mp4.withPatchedClock(true);
        assertSame(PlaybackInput.SEAMLESS_FILE,patched);
        assertNull(patched.demuxOption);
        assertTrue(patched.vlcOptions().contains("--network-caching=1500"));
        assertTrue(patched.vlcOptions().contains("--lumen-seamless-rate"));
        assertTrue(patched.vlcOptions().contains("--audio-time-stretch"));
        assertSame(PlaybackInput.STANDARD,PlaybackInput.STANDARD.withPatchedClock(true));
        assertFalse(PlaybackInput.STANDARD.vlcOptions().contains("--lumen-seamless-rate"));
    }
}
