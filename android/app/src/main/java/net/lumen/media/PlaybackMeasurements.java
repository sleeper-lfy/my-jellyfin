package net.lumen.media;

/** Monotonic playback measurements. Counters describe one decoder/bridge instance. */
final class PlaybackMeasurements {
    private static final long SPEED_OBSERVATION_MS=1500;
    private long bufferingSince=-1,bufferedMs=0,seekSince=-1,seekTarget=0,seekOrigin=0,candidatePosition=-1,candidateTime=-1;
    private long lastClockPosition=-1;
    SpeedChange holdStart,holdRestore;
    private SpeedChange pendingSpeedChange;
    int bufferingCount;
    long lastSeekMs=-1;
    void buffering(boolean active,long now) {
        finishElapsedSpeedChange(now);
        if(active&&bufferingSince<0){bufferingSince=now;bufferingCount++;}
        else if(!active&&bufferingSince>=0){bufferedMs+=Math.max(0,now-bufferingSince);bufferingSince=-1;}
    }
    long bufferingMs(long now){return bufferedMs+(bufferingSince<0?0:Math.max(0,now-bufferingSince));}
    void seek(long target,long origin,long now){
        finishSpeedChange(now);
        seekTarget=target;seekOrigin=origin;seekSince=now;lastSeekMs=-1;candidatePosition=-1;candidateTime=-1;
    }
    void speedChanging(float rate,boolean restoring,long now){
        finishSpeedChange(now);
        SpeedChange change=new SpeedChange(rate,now,lastClockPosition,bufferingCount,bufferingMs(now));
        if(restoring)holdRestore=change;
        else{holdStart=change;holdRestore=null;}
        pendingSpeedChange=change;
    }
    void speedResult(boolean restoring,HoldSpeed.Outcome outcome,long now){
        SpeedChange change=restoring?holdRestore:holdStart;
        if(change==null)return;
        change.outcome=outcome;
        if(change==pendingSpeedChange&&(outcome==HoldSpeed.Outcome.FAILED||outcome==HoldSpeed.Outcome.INTERRUPTED))
            finishSpeedChange(now);
    }
    void playbackPaused(long now){finishSpeedChange(now);}
    void finishElapsedSpeedChange(long now){
        if(pendingSpeedChange!=null&&now-pendingSpeedChange.requestedAt>=SPEED_OBSERVATION_MS)finishSpeedChange(now);
    }
    private void finishSpeedChange(long now){
        SpeedChange change=pendingSpeedChange;
        if(change==null)return;
        change.bufferingStarts=bufferingCount-change.initialBufferingCount;
        change.bufferedMs=bufferingMs(Math.min(now,change.requestedAt+SPEED_OBSERVATION_MS))-change.initialBufferedMs;
        change.pending=false;
        pendingSpeedChange=null;
    }
    void progress(long position,boolean playing,long now){
        // Native TimeChanged is a clock response, not a frame-presentation callback.
        finishElapsedSpeedChange(now);
        lastClockPosition=position;
        SpeedChange change=pendingSpeedChange;
        if(change!=null&&change.progressMs<0&&playing&&bufferingSince<0&&position>change.origin)change.progressMs=now-change.requestedAt;
        // Ignore queued positions at the old location and require two advancing samples.
        if(seekSince<0||!playing||bufferingSince>=0||position==seekOrigin||position<seekTarget||position-seekTarget>1500)return;
        if(candidatePosition>=0&&position>candidatePosition&&now>candidateTime){lastSeekMs=Math.max(0,now-seekSince);seekSince=-1;}
        else {candidatePosition=position;candidateTime=now;}
    }
    boolean seeking(){return seekSince>=0;}

    static final class SpeedChange {
        final float rate;
        HoldSpeed.Outcome outcome;
        private final long requestedAt,origin,initialBufferedMs;
        private final int initialBufferingCount;
        boolean pending;
        int bufferingStarts;
        long progressMs=-1,bufferedMs;

        SpeedChange(float rate,long requestedAt,long origin,int bufferingCount,long bufferedMs){
            this.rate=rate;
            this.pending=true;
            this.requestedAt=requestedAt;
            this.origin=origin;
            this.initialBufferingCount=bufferingCount;
            this.initialBufferedMs=bufferedMs;
        }
    }

    static final class Sample {
        private long previousTime=-1,previousBytes;
        private int previousDisplayed,previousLost;
        boolean ready;
        double mebibytesPerSecond,displayedPerSecond;
        long newlyLost;
        void update(long now,long bytes,int displayed,int lost){
            ready=previousTime>=0&&now>previousTime&&bytes>=previousBytes&&displayed>=previousDisplayed&&lost>=previousLost;
            if(ready){double seconds=(now-previousTime)/1000.0;mebibytesPerSecond=(bytes-previousBytes)/1048576.0/seconds;displayedPerSecond=(displayed-previousDisplayed)/seconds;newlyLost=(long)lost-previousLost;}
            previousTime=now;previousBytes=bytes;previousDisplayed=displayed;previousLost=lost;
        }
    }
}
