package net.lumen.media;

import android.content.Context;
import android.graphics.SurfaceTexture;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.opengl.GLES11Ext;
import android.opengl.GLES20;
import android.opengl.GLSurfaceView;
import android.opengl.Matrix;
import android.os.SystemClock;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.ViewConfiguration;
import android.view.Surface;
import android.view.SurfaceHolder;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.FloatBuffer;
import java.util.concurrent.atomic.AtomicBoolean;
import javax.microedition.khronos.egl.EGLConfig;
import javax.microedition.khronos.opengles.GL10;

/** Displays VLC's OES texture as flat video, VR180, or a flat screen inside VR. */
public final class VrVideoView extends GLSurfaceView implements GLSurfaceView.Renderer, SensorEventListener {
    public interface Listener { void ready(); void lost(); void failed(String reason); void tap(); void zoom(float fov); boolean gesture(android.view.View view,MotionEvent event); default void viewChanged(){} default void seekFromGaze(long position){} }
    private final Listener listener;
    private final SensorManager sensors;
    private final Sensor rotation;
    private final ScaleGestureDetector scaleGesture;
    private final int touchSlop;
    private boolean moved=false;
    private boolean swipeSeeking=true;
    public void setSwipeSeeking(boolean enabled){swipeSeeking=enabled;}
    private float downX,downY;
    private volatile SurfaceTexture texture;
    private volatile boolean surfaceReady=false;
    private final AtomicBoolean frame = new AtomicBoolean();
    private final float[] textureMatrix = new float[16];
    private final FloatBuffer vertices = ByteBuffer.allocateDirect(8*4).order(ByteOrder.nativeOrder()).asFloatBuffer();
    private int program, textureId, width, height;
    private volatile int maxTextureSize=4096;
    private volatile int videoWidth=1920, videoHeight=1080;
    private volatile boolean fish=false, headset=false, swap=false, tracking=true;
    private volatile boolean flatVideo=false;
    private volatile boolean cinema=false;
    private volatile boolean panoramaWindow;
    private boolean windowAdjusting;
    private volatile float displayAspect=16f/9f;
    private volatile VrProjection.CinemaScreen cinemaScreen=VrProjection.CinemaScreen.forAspect(displayAspect);
    private final VrCinemaGaze cinemaGaze=new VrCinemaGaze();
    private final VrCinemaOverlay cinemaOverlay=new VrCinemaOverlay();
    private volatile VrCinemaOverlay.Frame cinemaFrame=VrCinemaOverlay.Frame.HIDDEN;
    private boolean cinemaGazeAllowed, cinemaTouch, cinemaTickScheduled;
    private long cinemaPosition, cinemaDuration;
    private final Runnable cinemaTick=()->{cinemaTickScheduled=false;updateCinemaGaze();};
    private volatile BeautySettings beauty=new BeautySettings(null);
    private final String beautyCore;
    public void setBeauty(BeautySettings value){beauty=value;requestRender();}
    public void setProjection(boolean flat,boolean theater){
        setProjection(flat,theater,false);
    }
    public void setProjection(boolean flat,boolean theater,boolean window){
        if(flatVideo!=flat||cinema!=theater||panoramaWindow!=window){
            resetCinemaGaze();cinemaTouch=false;
            windowAdjusting=false;
        }
        if(panoramaWindow!=window){
            // Bake the direction actually on screen into the manual pose. A new tracking
            // baseline on return makes any phone movement during ordinary viewing irrelevant.
            yaw=VrProjection.wrap(yaw+sensorYaw);
            pitch=VrProjection.clampPitch(pitch+sensorPitch);
            sensorYaw=sensorPitch=0;
            motion.reset();
        }
        flatVideo=flat;cinema=theater;panoramaWindow=window;updateSensor();requestRender();
    }
    public void setWindowAdjusting(boolean adjusting){
        windowAdjusting=panoramaWindow&&adjusting;
    }
    public void setDisplayAspect(float value){
        if(Float.isFinite(value)&&value>0&&displayAspect!=value){
            displayAspect=value;
            cinemaScreen=VrProjection.CinemaScreen.forAspect(value);
        }
        requestRender();
    }
    private volatile float yaw=0, pitch=0, sensorYaw=0, sensorPitch=0, fov=90;
    private boolean resumed=false;
    private final VrMotionFilter motion=new VrMotionFilter();
    private float touchX, touchY;
    private final float[] rotationMatrix=new float[9];

    public VrVideoView(Context context, Listener listener) {
        super(context); this.listener=listener;
        beautyCore=BeautySettings.shader(context);
        touchSlop=ViewConfiguration.get(context).getScaledTouchSlop();
        scaleGesture=new ScaleGestureDetector(context,new ScaleGestureDetector.SimpleOnScaleGestureListener(){
            @Override public boolean onScale(ScaleGestureDetector detector){
                moved=true;setFov(fov/detector.getScaleFactor());listener.zoom(fov);return true;
            }
        });
        sensors=(SensorManager)context.getSystemService(Context.SENSOR_SERVICE);
        Sensor gameRotation=sensors.getDefaultSensor(Sensor.TYPE_GAME_ROTATION_VECTOR);
        rotation=gameRotation!=null?gameRotation:sensors.getDefaultSensor(Sensor.TYPE_ROTATION_VECTOR);
        setEGLContextClientVersion(2);
        setPreserveEGLContextOnPause(true);
        vertices.put(new float[]{-1,-1,1,-1,-1,1,1,1}).position(0);
        Matrix.setIdentityM(textureMatrix,0);
        setRenderer(this); setRenderMode(RENDERMODE_WHEN_DIRTY);
    }
    public SurfaceTexture videoTexture() { return surfaceReady?texture:null; }
    public boolean hasTracking() { return rotation != null; }
    public void configure(boolean fisheye, boolean stereoDisplay, boolean swapEyes, boolean headTracking) {
        if(tracking!=headTracking){motion.reset();sensorYaw=sensorPitch=0;}
        if(tracking!=headTracking||headset!=stereoDisplay)resetCinemaGaze();
        fish=fisheye; headset=stereoDisplay; swap=swapEyes; tracking=headTracking;
        updateSensor(); requestRender();
    }
    void setGazeAllowed(boolean allowed){
        cinemaGazeAllowed=allowed;
        if(!allowed)resetCinemaGaze();
    }
    void setGazePlayback(long position,long duration){
        cinemaPosition=position;cinemaDuration=duration;
        if(duration<=0)resetCinemaGaze();
        else if(cinemaGaze.visible())updateCinemaFrame();
    }
    boolean timelineVisible(){return cinemaGaze.visible();}
    float headYaw(){return VrProjection.wrap(yaw+sensorYaw);}
    void quickPanel(String label,float anchor,float pitchAnchor){
        cinemaFrame=new VrCinemaOverlay.Frame(false,true,0,-1,0,1,anchor,pitchAnchor,label);
        requestRender();
    }
    float headPitch(){return VrProjection.clampPitch(pitch+sensorPitch);}
    void bookmarkWheel(BookmarkWheel wheel){
        cinemaFrame=new VrCinemaOverlay.Frame(false,true,0,-1,0,1,0,0,wheel.title(),wheel);
        requestRender();
    }
    void bookmarkPanel(String label){
        resetCinemaGaze();
        if(label==null)return;
        cinemaFrame=new VrCinemaOverlay.Frame(false,true,0,-1,0,1,
            VrProjection.wrap(yaw+sensorYaw),VrProjection.clampPitch(pitch+sensorPitch),label);
        requestRender();
    }
    boolean toggleTimeline(){
        if(cinemaGaze.visible()){
            resetCinemaGaze();
            return false;
        }
        if(flatVideo||panoramaWindow||!resumed||!cinemaGazeAllowed||cinemaTouch||cinemaDuration<=0)return false;
        cinemaGaze.open(VrProjection.wrap(yaw+sensorYaw),VrProjection.clampPitch(pitch+sensorPitch));
        updateCinemaFrame();
        return true;
    }
    private void updateCinemaFrame(){
        VrCinemaOverlay.Frame next=cinemaGaze.visible()
            ?new VrCinemaOverlay.Frame(cinemaGaze.reticleVisible(),true,cinemaGaze.progress(),cinemaGaze.fraction(),
                cinemaPosition,cinemaDuration,cinemaGaze.anchorYaw(),cinemaGaze.anchorPitch(),null)
            :VrCinemaOverlay.Frame.HIDDEN;
        if(!next.equals(cinemaFrame)){cinemaFrame=next;requestRender();}
    }
    private void resetCinemaGaze(){
        if(cinemaTickScheduled){removeCallbacks(cinemaTick);cinemaTickScheduled=false;}
        cinemaGaze.close();
        if(cinemaFrame!=VrCinemaOverlay.Frame.HIDDEN){cinemaFrame=VrCinemaOverlay.Frame.HIDDEN;requestRender();}
    }
    private void updateCinemaGaze(){
        if(!cinemaGaze.visible()||cinemaTouch)return;
        long target=cinemaGaze.update(VrProjection.wrap(yaw+sensorYaw),VrProjection.clampPitch(pitch+sensorPitch),
            SystemClock.uptimeMillis(),cinemaDuration);
        if(target>=0){
            listener.seekFromGaze(target);
            cinemaPosition=target;
        }
        updateCinemaFrame();
        if(cinemaGaze.needsTick()&&!cinemaTickScheduled){cinemaTickScheduled=true;postOnAnimation(cinemaTick);}
    }
    public void setFov(float degrees) { fov=PlaybackPolicy.fov(degrees);requestRender(); }
    public float getFov(){return fov;}
    public float getViewYaw(){return yaw;}
    public float getViewPitch(){return pitch;}
    public void setViewAngles(float horizontal,float vertical){yaw=VrProjection.wrap(horizontal);pitch=VrProjection.clampPitch(vertical);updateCinemaGaze();requestRender();}
    void panBy(float horizontal,float vertical){
        setViewAngles(yaw+horizontal,pitch+vertical);
    }
    public void setTrackingParameters(float sensitivity,int smoothingMs,boolean invertPitch){motion.configure(sensitivity,smoothingMs,invertPitch);}
    public float getTrackingSensitivity(){return motion.sensitivity();}
    public int getTrackingSmoothing(){return motion.smoothingMs();}
    public boolean getTrackingInvertPitch(){return motion.inverted();}
    public void recenter() { yaw=pitch=sensorYaw=sensorPitch=0;motion.reset();resetCinemaGaze();requestRender(); }
    public int[] setVideoSize(int w,int h) {
        if(w<=0||h<=0)return new int[]{videoWidth,videoHeight};
        double scale=Math.min(1.0,(double)maxTextureSize/Math.max(w,h));
        int targetWidth=Math.max(2,((int)(w*scale)/2)*2),targetHeight=Math.max(2,((int)(h*scale)/2)*2);
        videoWidth=targetWidth;videoHeight=targetHeight;
        queueEvent(()->{if(texture!=null)texture.setDefaultBufferSize(targetWidth,targetHeight);});
        return new int[]{targetWidth,targetHeight};
    }
    @Override public void onResume() { super.onResume();resumed=true;sensorYaw=sensorPitch=0;motion.reset();updateSensor(); }
    @Override public void onPause() { resumed=false;cinemaTouch=false;resetCinemaGaze();sensors.unregisterListener(this);super.onPause(); }
    private void updateSensor() {
        sensors.unregisterListener(this);
        if(resumed && tracking && !flatVideo && !panoramaWindow && rotation!=null)sensors.registerListener(this,rotation,SensorManager.SENSOR_DELAY_GAME);
        if(!tracking)sensorYaw=sensorPitch=0;
    }
    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        surfaceReady=false;
        listener.lost(); // Detach VLC before destroying its consumer surface.
        super.surfaceDestroyed(holder);
    }
    private static int compile(int kind,String source) {
        int shader=GLES20.glCreateShader(kind);GLES20.glShaderSource(shader,source);GLES20.glCompileShader(shader);
        int[] ok=new int[1];GLES20.glGetShaderiv(shader,GLES20.GL_COMPILE_STATUS,ok,0);
        if(ok[0]==0)throw new IllegalStateException(GLES20.glGetShaderInfoLog(shader));return shader;
    }
    @Override public void onSurfaceCreated(GL10 gl,EGLConfig config) {
        try {
            program=0;
            cinemaOverlay.newGlContext();
            if(texture!=null){texture.release();texture=null;}
            int[] maximum=new int[1];GLES20.glGetIntegerv(GLES20.GL_MAX_TEXTURE_SIZE,maximum,0);maxTextureSize=maximum[0];
            int[] ids=new int[1];GLES20.glGenTextures(1,ids,0);textureId=ids[0];
            GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES,textureId);
            GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES,GLES20.GL_TEXTURE_MIN_FILTER,GLES20.GL_LINEAR);
            GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES,GLES20.GL_TEXTURE_MAG_FILTER,GLES20.GL_LINEAR);
            GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES,GLES20.GL_TEXTURE_WRAP_S,GLES20.GL_CLAMP_TO_EDGE);
            GLES20.glTexParameteri(GLES11Ext.GL_TEXTURE_EXTERNAL_OES,GLES20.GL_TEXTURE_WRAP_T,GLES20.GL_CLAMP_TO_EDGE);
            int vs=compile(GLES20.GL_VERTEX_SHADER,"attribute vec2 position; varying vec2 uv; void main(){uv=position*.5+.5;gl_Position=vec4(position,0,1);}");
            int fs=compile(GLES20.GL_FRAGMENT_SHADER,VrProjection.FRAGMENT.replace("BEAUTY_CORE",beautyCore));
            program=GLES20.glCreateProgram();GLES20.glAttachShader(program,vs);GLES20.glAttachShader(program,fs);GLES20.glLinkProgram(program);
            GLES20.glDeleteShader(vs);GLES20.glDeleteShader(fs);
            int[] ok=new int[1];GLES20.glGetProgramiv(program,GLES20.GL_LINK_STATUS,ok,0);
            if(ok[0]==0)throw new IllegalStateException(GLES20.glGetProgramInfoLog(program));
            texture=new SurfaceTexture(textureId);texture.setDefaultBufferSize(videoWidth,videoHeight);
            texture.setOnFrameAvailableListener(t->{frame.set(true);requestRender();});

        }catch(RuntimeException error){post(()->listener.failed(error.getMessage()));}
    }
    @Override public void onSurfaceChanged(GL10 gl,int w,int h) { width=w;height=h;surfaceReady=true;post(listener::ready); }
    private int uniform(String name) { return GLES20.glGetUniformLocation(program,name); }
    @Override public void onDrawFrame(GL10 gl) {
        GLES20.glClearColor(0,0,0,1);GLES20.glClear(GLES20.GL_COLOR_BUFFER_BIT);
        if(texture==null||program==0||height==0)return;
        if(frame.getAndSet(false)){texture.updateTexImage();texture.getTransformMatrix(textureMatrix);}
        GLES20.glUseProgram(program);GLES20.glActiveTexture(GLES20.GL_TEXTURE0);GLES20.glBindTexture(GLES11Ext.GL_TEXTURE_EXTERNAL_OES,textureId);
        GLES20.glUniform1i(uniform("video"),0);GLES20.glUniformMatrix4fv(uniform("texMatrix"),1,false,textureMatrix,0);
        GLES20.glUniform2f(uniform("angles"),(float)Math.toRadians(yaw+sensorYaw),(float)Math.toRadians(VrProjection.clampPitch(pitch+sensorPitch)));
        GLES20.glUniform1f(uniform("tanHalfFov"),(float)Math.tan(Math.toRadians(fov/2)));
        GLES20.glUniform1i(uniform("fish"),fish?1:0);
        boolean flat=flatVideo,theater=cinema;
        GLES20.glUniform1i(uniform("flatVideo"),flat?1:0);
        GLES20.glUniform1i(uniform("cinema"),theater?1:0);
        GLES20.glUniform1i(uniform("cinemaHud"),1);
        VrCinemaOverlay.Frame hud=flat||panoramaWindow?VrCinemaOverlay.Frame.HIDDEN:cinemaFrame;
        GLES20.glUniform1i(uniform("cinemaTimeline"),hud.visible()?1:0);
        if(theater){
            VrProjection.CinemaScreen screen=cinemaScreen;
            GLES20.glUniform2f(uniform("cinemaScreen"),screen.halfWidth(),screen.halfHeight());
        }
        if(hud.visible()){
            GLES20.glUniform1i(uniform("bookmarkWheel"),hud.wheel()!=null?1:0);
            GLES20.glUniform2f(uniform("hudAnchor"),(float)Math.toRadians(hud.anchorYaw()),(float)Math.toRadians(hud.anchorPitch()));
            GLES20.glUniform1i(uniform("cinemaReticle"),hud.reticle()?1:0);
            GLES20.glUniform1f(uniform("cinemaDwell"),hud.dwell());
            cinemaOverlay.bind(hud);
        }
        GLES20.glUniform1f(uniform("videoAspect"),displayAspect);
        BeautySettings filter=beauty;
        GLES20.glUniform2f(uniform("beautyAmount"),filter.enabled?filter.smoothing:0,filter.enabled?filter.brighten:0);
        GLES20.glUniform2f(uniform("pixelStep"),1f/Math.max(1,videoWidth),1f/Math.max(1,videoHeight));
        GLES20.glUniform2f(uniform("texel"),1f/Math.max(1,videoWidth/2),.5f/Math.max(1,videoHeight));
        int attr=GLES20.glGetAttribLocation(program,"position");GLES20.glEnableVertexAttribArray(attr);vertices.position(0);
        GLES20.glVertexAttribPointer(attr,2,GLES20.GL_FLOAT,false,0,vertices);
        int eyes=viewportCount();
        for(int eye=0;eye<eyes;eye++) {
            int left=eye*width/eyes,right=(eye+1)*width/eyes;
            GLES20.glViewport(left,0,right-left,height);
            GLES20.glUniform1f(uniform("aspect"),(float)(right-left)/height);
            GLES20.glUniform1f(uniform("eye"),swap?1-eye:eye);
            float start=flat||theater?0f:(swap?1-eye:eye)*.5f,end=flat||theater?1f:start+.5f;
            GLES20.glUniform4f(uniform("sampleBounds"),start+.5f/videoWidth,.5f/videoHeight,end-.5f/videoWidth,1f-.5f/videoHeight);
            GLES20.glDrawArrays(GLES20.GL_TRIANGLE_STRIP,0,4);
        }
        GLES20.glDisableVertexAttribArray(attr);
    }
    int viewportCount(){return !flatVideo&&!panoramaWindow&&headset?2:1;}
    @Override public boolean onTouchEvent(MotionEvent event) {
        if(!flatVideo&&!panoramaWindow){
            int action=event.getActionMasked();
            if(action==MotionEvent.ACTION_DOWN){
                cinemaTouch=true;
                if(cinemaGaze.visible()){cinemaGaze.suspendForTouch();updateCinemaFrame();}
            }
            else if(action==MotionEvent.ACTION_UP||action==MotionEvent.ACTION_CANCEL)cinemaTouch=false;
        }
        if(panoramaWindow&&!windowAdjusting)return listener.gesture(this,event);
        scaleGesture.onTouchEvent(event);
        if(flatVideo||(!panoramaWindow&&swipeSeeking))return listener.gesture(this,event);
        if(event.getActionMasked()==MotionEvent.ACTION_DOWN){
            downX=touchX=event.getX();downY=touchY=event.getY();moved=false;return true;
        }
        if(event.getPointerCount()>1||event.getActionMasked()==MotionEvent.ACTION_POINTER_UP){
            moved=true;touchX=event.getX();touchY=event.getY();return true;
        }
        if(event.getActionMasked()==MotionEvent.ACTION_MOVE){
            if(Math.hypot(event.getX()-downX,event.getY()-downY)>touchSlop)moved=true;
            if(moved&&!scaleGesture.isInProgress()){
                yaw=VrProjection.wrap(yaw-(event.getX()-touchX)*.15f);
                pitch=VrProjection.clampPitch(pitch+(event.getY()-touchY)*.15f);
                requestRender();
            }
            touchX=event.getX();touchY=event.getY();return true;
        }
        if(event.getActionMasked()==MotionEvent.ACTION_UP){if(!moved)performClick();else listener.viewChanged();return true;}
        return true;
    }
    @Override public boolean performClick(){super.performClick();listener.tap();return true;}
    @Override public void onSensorChanged(SensorEvent event) {
        if(!tracking||!resumed||flatVideo||panoramaWindow)return;
        SensorManager.getRotationMatrixFromVector(rotationMatrix,event.values);
        motion.update(rotationMatrix,event.timestamp);sensorYaw=motion.yaw();sensorPitch=motion.pitch();
        updateCinemaGaze();
        requestRender();
    }
    @Override public void onAccuracyChanged(Sensor sensor,int accuracy) {}
    public void release() {
        resetCinemaGaze();
        sensors.unregisterListener(this);
        // Call after the decoder and GL thread have stopped.
        if(texture!=null){texture.release();texture=null;}
    }
}
