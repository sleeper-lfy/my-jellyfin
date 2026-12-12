package net.lumen.media;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.PictureInPictureParams;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.content.pm.ActivityInfo;
import android.content.res.Configuration;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.text.TextUtils;
import android.view.WindowManager;
import android.widget.*;
import net.lumen.media.ui.theme.NativeActionTokens;
import org.videolan.libvlc.LibVLC;
import org.videolan.libvlc.Media;
import org.videolan.libvlc.MediaPlayer;
import org.videolan.libvlc.util.VLCVideoLayout;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.ArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

public final class PlayerActivity extends Activity {
    private static final long BACKDROP_SAMPLE_INTERVAL_MS=400;
    private final ExecutorService network=Executors.newSingleThreadExecutor();
    private final Handler handler=new Handler(Looper.getMainLooper());
    private final AtomicBoolean pendingTick=new AtomicBoolean(false);
    private Api api;
    private Api.Cancellation loadCancellation;
    private AlertDialog filePicker;
    private boolean externalPlayback=false,externalLoading=false,externalResumed=false,externalPlayWhenResumed=false;
    private ExternalVideoSource externalSource;
    private android.os.CancellationSignal externalResolution;
    private ExternalVideoSource.OpenedMedia externalMedia;
    private MediaPlayer player;
    private boolean playerGlRendering=false;
    private PlaybackInput playbackInput=PlaybackInput.STANDARD;
    private PlaybackInput inputOverride;
    private LibVLC vlc;
    private PlaybackBridge bridge;
    private VLCVideoLayout video;
    private VrVideoView vrVideo;
    private boolean vrEnabled=false, vrCinema=false, vrFish=false, vrHeadset=false, vrSwap=false, vrTracking=true;
    private enum ViewingMode { NORMAL, CINEMA, VR180, PANORAMA_WINDOW }
    private boolean panoramaWindow, adjustingView, playerForeground;
    private Button viewingAction, adjustViewAction;
    private boolean pictureInPicture,pictureInPictureRequested;
    private double pictureAspect=16.0/9;
    private BeautySettings beauty=new BeautySettings(null);
    private boolean beautyUnavailable=false;
    private boolean usesGlVideo(){return vrEnabled||panoramaWindow||beauty.enabled&&!beautyUnavailable;}
    private FrameLayout root,overlay,bottomDock,seekPreview,volumePopup;
    private PlaybackBackdrop backdrop;
    private PlaybackIconButton playbackFeedback;
    private com.google.android.material.progressindicator.CircularProgressIndicator loadingIndicator;
    private TextView previewTime;
    private ImageView previewImage;
    private ImageRequests previewRequests;
    private SeekBar volumeSlider;
    private Button volumeAction,fullscreenAction;
    private LinearLayout rightActions;
    private Boolean chromePlaying;
    private boolean showLandscapeLabels, pointerOverVolume, trackingVolume;
    private long lastTapTime;
    private float lastTapX,lastTapY;
    private String previewPath="";
    private final Runnable hideVolume=()->showVolume(false);
    private final Runnable endFeedback=()->{
        playbackFeedback.animate().alpha(0).setDuration(200)
            .withEndAction(()->playbackFeedback.setVisibility(View.GONE)).start();
    };
    private final Runnable sampleBackdrop=this::updateBackdrop;
    private LinearLayout topBar,bottomBar,vrBar,playbackRow,transportControls;
    private boolean compactTransport=false,portraitControls=false,holdActivated=false,vrToolbarFits=false;
    private int controlWidth=-1,controlHeight=-1;
    private float controlFont=-1;
    private LinearLayout personalRow,landscapePersonal,quickRow,portraitInfo,bottomActions,timelineRow;
    private View quickSpacer;
    private TextView portraitTitle,portraitMeta,portraitHoldHint;
    private Button topBookmark,railBookmark,railMore,rotate;
    private final HoldSpeed holdSpeed=new HoldSpeed((task, delayMs)->{
        handler.postDelayed(task,delayMs);
        return ()->handler.removeCallbacks(task);
    });
    private final Runnable beginHoldSpeed=this::beginTemporarySpeed;
    private void beginTemporarySpeed(){
        if(player==null||!player.isPlaying()||this.buffering||vrEnabled||smallWindow()||this.swipeCancelled||this.swipeSeeking||this.dragging||this.playbackDialogs>0)return;
        final MediaPlayer decoder=player;
        final PlaybackMeasurements observation=measurements;
        holdActivated=true;
        if(holdSpeed.begin(new HoldSpeed.Decoder(){
            public float rate(){return decoder.getRate();}
            public boolean rate(float value,boolean restoring){
                if(player!=decoder)return false;
                decoder.setRate(value);
                return true;
            }
            public void starting(float target,boolean restoring){
                observation.speedChanging(target,restoring,android.os.SystemClock.elapsedRealtime());
            }
            public void finished(boolean restoring,HoldSpeed.Outcome outcome){
                observation.speedResult(restoring,outcome,android.os.SystemClock.elapsedRealtime());
                if(outcome==HoldSpeed.Outcome.FAILED&&player==decoder){
                    showChromeAfterHold();
                    setPlaybackNotice(restoring?"恢复原速失败，请重新选择播放速度":"未能切换长按倍速",Notice.WARNING);
                }
            }
        })){
            // Preserve control layout and suspend backdrop readback during the rate switch.
            overlay.setVisibility(View.INVISIBLE);
            handler.removeCallbacks(sampleBackdrop);
            hideSeekPreview();
            showVolume(false);
        }
    }

    private PlayerController controller;
    private Button projection,eyeMode,quickSpeed,quickFiles;
    private PlaybackIconButton centerPause,noticePause;
    private TextView gestureHint;
    private boolean vrSwipeSeek=true,swipeSeeking=false,swipeCancelled=false;
    private float swipeX,swipeY;
    private long swipeStart,swipeTarget;
    private final Runnable hideGesture=()->gestureHint.setVisibility(View.GONE);
    private boolean controlsVisible=true,immersive=true;
    private int orientationMode=0,videoOrientation=PlaybackPolicy.UNKNOWN;
    private int lastRequestedOrientation=Integer.MIN_VALUE;
    private final Runnable hideControls=()->{if(canHideChrome())showControls(false,true);};
    private final Runnable refreshSurfaces=()->{if(player!=null&&!usesGlVideo())player.updateVideoSurfaces();};
    private PlaybackSeekBar seek;
    private TextView time;
    private Button pause,previousVideo,nextVideo;
    private Button beautyControl;
    private int playbackDialogs=0;
    private Button personalRating,personalFavorite,personalLike,personalDisliked;
    private boolean personalDialogOpen=false;
    private final java.util.Set<Long> personalPending=new java.util.HashSet<>();
    private boolean navigationPending=false;
    private int browsePosition=-1;
    private boolean software=false,dragging=false,ready=false,buffering=false;
    private int decoderMode=PlaybackDecoderPolicy.AUTOMATIC;
    private PlaybackMeasurements measurements=new PlaybackMeasurements();
    private long lastPosition=0;
    private android.media.AudioManager audio;
    private android.media.AudioFocusRequest audioFocus;
    private TextView title,status;
    private enum Notice { NONE, LOADING, WARNING, ERROR }
    private Notice playbackNotice=Notice.NONE;
    private JSONObject work,file;
    private JSONObject filePreferences=new JSONObject(),vrPreferenceBaseline=new JSONObject();
    private boolean preferencesDirty=false,pauseAfterStyleChange=false;
    private final Runnable persistPreferences=this::flushPreferences;
    private boolean remoteViewPending;
    private final Runnable persistRemoteView=this::flushRemoteView;
    private JSONArray subtitles=new JSONArray();
    private String session;
    private ProgressRecovery.Session progressRecovery;
    private long sequence=0,resumeMs=0,desiredWork=0,desiredFile=0;
    private volatile int generation=0;
    private int seekGuard=0;
    private boolean started=false,queueMode=false,ending=false;
    private final Runnable heartbeat=new Runnable(){@Override public void run(){updateProgress();tick(false,false);handler.postDelayed(this,1000);}};

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        externalPlayback=android.content.Intent.ACTION_VIEW.equals(getIntent().getAction());
        if(!externalPlayback){Connection connection=Connection.load(this);if(connection==null){finish();return;}api=new Api(connection);}
        android.content.SharedPreferences prefs=getSharedPreferences("playback",0);
        vrFish=prefs.getBoolean("vr_fish",false);vrHeadset=prefs.getBoolean("vr_headset",false);
        vrSwap=prefs.getBoolean("vr_swap",false);vrTracking=prefs.getBoolean("vr_tracking",true);
        orientationMode=prefs.getInt("orientation",0);vrSwipeSeek=prefs.getBoolean("vr_swipe_seek",true);
        if(externalPlayback){decoderMode=PlaybackDecoderPolicy.load(prefs);software=decoderMode==PlaybackDecoderPolicy.SOFTWARE;resumeMs=state==null?0:Math.max(0,state.getLong("external_position",0));}
        buildPlayerUi(prefs);
        controller=new PlayerController(this,new PlayerController.Host(){
            public void action(ControllerBindings.Action action){performAction(action);}
            public void seek(long position){seekTo(position);}
            public boolean vrActive(){return vrEnabled;}
            public void compact(CompactRemote.Input input){compactAction(input);}
        });
        audio=(android.media.AudioManager)getSystemService(AUDIO_SERVICE);
        audioFocus=new android.media.AudioFocusRequest.Builder(android.media.AudioManager.AUDIOFOCUS_GAIN)
            .setAudioAttributes(new android.media.AudioAttributes.Builder().setUsage(android.media.AudioAttributes.USAGE_MEDIA).setContentType(android.media.AudioAttributes.CONTENT_TYPE_MOVIE).build())
            .setOnAudioFocusChangeListener(change->{if(change<0 && player!=null){cancelHoldSpeed();player.pause();tick(false,false);showControls(true);}},handler).build();
        setVolumeControlStream(android.media.AudioManager.STREAM_MUSIC);
        setPlayerImmersive(true);applyOrientation();
        if(externalPlayback){title.setText("正在读取外部视频…");loadExternalSource();}
        else {queueMode=getIntent().getBooleanExtra("queue",false);browsePosition=getIntent().getIntExtra("browse_position",-1);desiredWork=getIntent().getLongExtra("work_id",0);desiredFile=getIntent().getLongExtra("file_id",0);}
    }
    private void loadExternalSource(){
        if(!externalPlayback||externalSource!=null||externalLoading||isDestroyed())return;
        externalLoading=true;final android.os.CancellationSignal cancellation=new android.os.CancellationSignal();externalResolution=cancellation;final android.content.Intent sourceIntent=new android.content.Intent(getIntent());setPlaybackNotice("正在读取外部视频…",Notice.LOADING);
        network.execute(()->{
            try{ExternalVideoSource source=ExternalVideoSource.from(this,sourceIntent,cancellation);runOnUiThread(()->{
                // Metadata belongs to the URI resolution, not a decoder/render generation.
                // Decoder or VR choices made while a provider is slow remain applicable.
                if(isDestroyed()||externalResolution!=cancellation){source.close();return;}
                if(cancellation.isCanceled()){externalLoading=false;externalResolution=null;source.close();return;}
                externalLoading=false;externalResolution=null;externalSource=source;title.setText(source.title());refreshPersonal();updatePortraitInfo();if(started)startPlayback();
            });}catch(Exception failure){runOnUiThread(()->{if(!isDestroyed()&&externalResolution==cancellation){externalLoading=false;externalResolution=null;error(failure);}});}
        });
    }
    private void closeExternalSource(){externalLoading=false;if(externalResolution!=null){externalResolution.cancel();externalResolution=null;}if(externalSource!=null){externalSource.close();externalSource=null;}}
    private boolean libraryAction(String name){return name.equals("自动播放下一集")||name.equals("选集 / 文件")||name.equals("时间点书签")||name.equals("我的评价")||name.equals("播放队列")||name.equals("上个视频")||name.equals("下个视频");}
    private boolean requireLibrary(String feature){if(!externalPlayback)return true;com.google.android.material.snackbar.Snackbar.make(root,"外部视频独立播放，"+feature+"仅适用于媒体库影片",com.google.android.material.snackbar.Snackbar.LENGTH_LONG).setBackgroundTint(NativeActionTokens.surfaceContainerHigh(true)).setTextColor(NativeActionTokens.onSurface(true)).show();return false;}
    private AlertDialog showDialog(AlertDialog.Builder builder){AlertDialog dialog=builder.show();MediaStyle.dialogActions(dialog);return dialog;}
    private int dp(int value){return Math.round(value*getResources().getDisplayMetrics().density);}
    private TextView label(String text,float size){
        TextView view=new TextView(this);view.setText(text);view.setTextColor(PlayerChrome.text());view.setTextSize(size);
        return view;
    }
    private Button button(String label,Runnable action){
        Button button=MediaStyle.action(this);button.setText(label);MediaStyle.button(button,false,false,false);button.setContentDescription(label);
        button.setOnClickListener(v->{showControls(true);action.run();scheduleHide();});return button;
    }
    private Button addButton(LinearLayout layout,String label,Runnable action){
        Button button=button(label,action);button.setSingleLine(true);
        layout.addView(button,new LinearLayout.LayoutParams(0,dp(48),1));return button;
    }
    private PlaybackIconButton iconButton(String symbol,String description,Runnable action){
        PlaybackIconButton control=new PlaybackIconButton(this,symbol,description);
        control.setOnClickListener(v->{showControls(true);action.run();scheduleHide();});return control;
    }
    private PlaybackIconButton addIcon(LinearLayout row,String symbol,String description,Runnable action){
        PlaybackIconButton control=iconButton(symbol,description,action);
        control.setBackground(PlayerChrome.ghostTransportBackground(this));
        row.addView(control,new LinearLayout.LayoutParams(0,dp(48),1));return control;
    }
    private Button addQuickAction(String name,String symbol,Runnable action){
        Button control=button(name,action);PlayerChrome.quiet(control,symbol,true);quickRow.addView(control,new LinearLayout.LayoutParams(0,dp(56),1));return control;
    }
    private Button addVrAction(String name,String symbol,String description,Runnable action){
        Button control=button(name,action);control.setContentDescription(description);PlayerChrome.quiet(control,symbol,true);vrBar.addView(control,new LinearLayout.LayoutParams(0,dp(64),1));return control;
    }
    private void refreshQuickSpeed(){
        if(quickSpeed==null)return;
        String rate=PlaybackPolicy.speedLabel(getSharedPreferences("player",0).getFloat("speed",1))+"×";
        String value=portraitControls?rate+"\n倍速":showLandscapeLabels?"倍速":"";
        if(!value.contentEquals(quickSpeed.getText()))quickSpeed.setText(value);
        quickSpeed.setContentDescription("倍速 · "+rate);
        quickSpeed.setTooltipText("倍速 · "+rate);
    }
    private void refreshVrToolbar(){
        if(projection!=null){projection.setEnabled(!vrCinema);projection.setText(vrCinema?"影院银幕":vrFish?"鱼眼投影":"标准投影");PlayerChrome.quiet(projection,"projection",true);}
        if(eyeMode!=null){eyeMode.setText(vrHeadset?"双眼":"单眼");eyeMode.setSelected(vrHeadset);PlayerChrome.quiet(eyeMode,"eyes",true);}
    }
    private GradientDrawable shade(boolean top,boolean stronger){
        return new GradientDrawable(top?GradientDrawable.Orientation.TOP_BOTTOM:GradientDrawable.Orientation.BOTTOM_TOP,
            new int[]{PlayerChrome.alpha(NativeActionTokens.scrim(true),230),PlayerChrome.alpha(NativeActionTokens.scrim(true),stronger?184:120),android.graphics.Color.TRANSPARENT});
    }
    private void buildPlayerUi(android.content.SharedPreferences prefs){
        root=new FrameLayout(this){@Override protected void onMeasure(int ws,int hs){arrangePlayerControls(View.MeasureSpec.getSize(ws),View.MeasureSpec.getSize(hs));super.onMeasure(ws,hs);}};root.setBackgroundColor(NativeActionTokens.background(true));
        video=new VLCVideoLayout(this);root.addView(video,new FrameLayout.LayoutParams(-1,-1));
        View touch=new View(this);touch.setTag("videoGestures");root.addView(touch,new FrameLayout.LayoutParams(-1,-1));touch.setOnClickListener(v->videoTap());touch.setOnTouchListener(this::playbackTouch);
        vrVideo=new VrVideoView(this,new VrVideoView.Listener(){
            public void ready(){if(started&&usesGlVideo())startPlayback();}
            public void lost(){if(usesGlVideo()&&player!=null)stopPlayback(false);}
            public void failed(String reason){stopPlayback(false);beautyUnavailable=true;setVrEnabled(false);updateRenderMode();startPlayback();setPlaybackNotice("GPU 滤镜不可用，已恢复普通播放："+reason,Notice.WARNING);showControls(true);}
            public void tap(){videoTap();}public void zoom(float fov){saveFov(fov);}public void viewChanged(){saveVrPreferences();}public boolean gesture(View view,MotionEvent event){return playbackTouch(view,event);}
            public void seekFromGaze(long position){seekTo(position);}
        });vrVideo.setSwipeSeeking(vrSwipeSeek);vrVideo.setFov(prefs.getInt("vr_fov",90));vrVideo.setVisibility(View.GONE);root.addView(vrVideo,new FrameLayout.LayoutParams(-1,-1));
        overlay=new FrameLayout(this);root.addView(overlay,new FrameLayout.LayoutParams(-1,-1));
        topBar=new LinearLayout(this);topBar.setGravity(Gravity.CENTER_VERTICAL);topBar.setPadding(0,dp(8),0,dp(8));topBar.setBackground(shade(true,false));
        topBar.addView(iconButton("back","返回影片详情",this::finish),new LinearLayout.LayoutParams(dp(48),dp(48)));
        title=label("正在载入…",NativeActionTokens.titleMediumSp());title.setSingleLine(true);title.setTypeface(android.graphics.Typeface.DEFAULT,android.graphics.Typeface.BOLD);title.setEllipsize(TextUtils.TruncateAt.END);topBar.addView(title,new LinearLayout.LayoutParams(0,-2,1));
        landscapePersonal=new LinearLayout(this);
        landscapePersonal.setTag("landscapePersonalActions");
        landscapePersonal.setGravity(Gravity.CENTER_VERTICAL);
        landscapePersonal.setVisibility(View.GONE);
        topBar.addView(landscapePersonal,new LinearLayout.LayoutParams(-2,dp(48)));
        topBookmark=iconButton("bookmark","时间点书签",this::bookmarkMenu);topBar.addView(topBookmark,new LinearLayout.LayoutParams(dp(48),dp(48)));
        noticePause=iconButton("play","播放 / 暂停",()->performAction(ControllerBindings.Action.TOGGLE));noticePause.setTag("playerNoticePause");noticePause.setVisibility(View.GONE);topBar.addView(noticePause,new LinearLayout.LayoutParams(dp(48),dp(48)));
        rotate=iconButton("fullscreen","横屏观看",()->{orientationMode=PlaybackPolicy.LANDSCAPE;applyOrientation();});topBar.addView(rotate,new LinearLayout.LayoutParams(dp(48),dp(48)));
        adjustViewAction=button("调整视角",()->setAdjustingView(!adjustingView));
        adjustViewAction.setTag("playerVrAdjustView");
        topBar.addView(adjustViewAction,new LinearLayout.LayoutParams(-2,dp(48)));
        viewingAction=button("VR 影院",this::toggleViewingMode);
        viewingAction.setTag("playerVrViewingMode");
        topBar.addView(viewingAction,new LinearLayout.LayoutParams(-2,dp(48)));
        refreshViewingActions();
        topBar.addView(iconButton("settings","播放选项",this::playbackSettings),new LinearLayout.LayoutParams(dp(48),dp(48)));overlay.addView(topBar,new FrameLayout.LayoutParams(-1,-2,Gravity.TOP));
        portraitInfo=new LinearLayout(this);portraitInfo.setOrientation(LinearLayout.VERTICAL);portraitInfo.setPadding(dp(8),dp(8),dp(8),dp(8));portraitInfo.setTag("portraitFilmInfo");
        portraitTitle=label("",NativeActionTokens.titleLargeSp());portraitTitle.setMaxLines(2);portraitTitle.setEllipsize(TextUtils.TruncateAt.END);portraitTitle.setTypeface(android.graphics.Typeface.DEFAULT,android.graphics.Typeface.BOLD);portraitInfo.addView(portraitTitle);
        portraitTitle.setOnClickListener(v->{if(work!=null)showDialog(new AlertDialog.Builder(this).setTitle("影片信息").setMessage(work.optString("title")+"\n"+(file==null?"":file.optString("name"))).setPositiveButton("关闭",null));});
        portraitMeta=label("",NativeActionTokens.labelMediumSp());portraitMeta.setTextColor(PlayerChrome.muted());portraitMeta.setMaxLines(2);portraitMeta.setEllipsize(TextUtils.TruncateAt.END);portraitInfo.addView(portraitMeta);overlay.addView(portraitInfo);
        portraitHoldHint=label("长按 2×",NativeActionTokens.labelMediumSp());portraitHoldHint.setTextColor(PlayerChrome.accent());portraitHoldHint.setGravity(Gravity.CENTER);portraitHoldHint.setPadding(dp(16),dp(6),dp(16),dp(6));portraitHoldHint.setBackground(MediaStyle.surface(this,NativeActionTokens.surfaceContainerHigh(true),0,20));portraitHoldHint.setTag("playerHoldHint");overlay.addView(portraitHoldHint);
        personalRow=new LinearLayout(this);personalRow.setGravity(Gravity.CENTER);personalRow.setTag("playerPersonalActions");
        personalRating=button("评分",this::choosePersonalRating);personalRating.setContentDescription("我的评分");personalRating.setTag("playerRating");
        personalFavorite=button("收藏",()->togglePersonal("favorite"));personalFavorite.setTag("playerFavorite");
        personalLike=button(getString(R.string.player_like),()->togglePersonal("liked"));personalLike.setTag("playerLike");
        railBookmark=button("书签",this::bookmarkMenu);railMore=button("更多",this::playbackSettings);
        for(Button action:new Button[]{personalFavorite,personalRating,railBookmark,railMore})personalRow.addView(action);overlay.addView(personalRow);
        transportControls=new LinearLayout(this);transportControls.setGravity(Gravity.CENTER);transportControls.setTag("playerCenterTransport");
        centerPause=iconButton("play","播放",()->performAction(ControllerBindings.Action.TOGGLE));centerPause.setBackground(MediaStyle.surface(this,PlayerChrome.alpha(NativeActionTokens.scrim(true),145),0,40));transportControls.addView(centerPause,new LinearLayout.LayoutParams(dp(64),dp(64)));overlay.addView(transportControls);
        playbackRow=new LinearLayout(this);playbackRow.setGravity(Gravity.CENTER_VERTICAL);playbackRow.setTag("playbackTransport");
        previousVideo=addIcon(playbackRow,"previous","上个视频",()->stepVideo(-1));
        addIcon(playbackRow,"backward","后退 10 秒",()->performAction(ControllerBindings.Action.BACKWARD));
        pause=addIcon(playbackRow,"play","播放",()->performAction(ControllerBindings.Action.TOGGLE));
        addIcon(playbackRow,"forward","快进 10 秒",()->performAction(ControllerBindings.Action.FORWARD));
        nextVideo=addIcon(playbackRow,"next","下个视频",()->stepVideo(1));
        vrBar=new LinearLayout(this);vrBar.setGravity(Gravity.CENTER);vrBar.setTag("playerVrToolbar");vrBar.setBackground(MediaStyle.surface(this,PlayerChrome.alpha(NativeActionTokens.surfaceContainerHigh(true),235),0,16));
        addVrAction("回正","recenter","VR 视角回正",()->performAction(ControllerBindings.Action.RECENTER));addVrAction("缩小","zoom-out","VR 视角拉远",()->performAction(ControllerBindings.Action.ZOOM_OUT));addVrAction("放大","zoom-in","VR 视角拉近",()->performAction(ControllerBindings.Action.ZOOM_IN));
        projection=addVrAction(vrFish?"鱼眼投影":"标准投影","projection","切换 VR 投影方式",()->performAction(ControllerBindings.Action.PROJECTION));
        eyeMode=addVrAction(vrHeadset?"双眼":"单眼","eyes","切换 VR 单眼 / 双眼",()->{vrHeadset=!vrHeadset;vrVideo.configure(vrFish,vrHeadset,vrSwap,vrTracking);getSharedPreferences("playback",0).edit().putBoolean("vr_headset",vrHeadset).apply();saveVrPreferences();refreshVrToolbar();});overlay.addView(vrBar);vrBar.setVisibility(View.GONE);
        bottomBar=new LinearLayout(this);bottomBar.setOrientation(LinearLayout.VERTICAL);bottomBar.setPadding(dp(8),dp(8),dp(8),dp(4));bottomBar.setBackground(shade(false,false));
        timelineRow=new LinearLayout(this);timelineRow.setGravity(Gravity.CENTER_VERTICAL);timelineRow.setTag("playerTimeline");
        seek=new PlaybackSeekBar(this);seek.setTag("playerSeek");seek.setMax(10000);seek.setContentDescription("播放进度");seek.setPadding(dp(4),0,dp(4),0);seek.setProgressTintList(android.content.res.ColorStateList.valueOf(PlayerChrome.accent()));seek.setThumbTintList(android.content.res.ColorStateList.valueOf(PlayerChrome.text()));seek.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(PlayerChrome.alpha(PlayerChrome.muted(),130)));timelineRow.addView(seek,new LinearLayout.LayoutParams(0,dp(48),1));
        time=label("0:00:00 / 0:00:00",NativeActionTokens.labelSmallSp());time.setTag("playerTime");time.setGravity(Gravity.END|Gravity.CENTER_VERTICAL);timelineRow.addView(time,new LinearLayout.LayoutParams(-2,-2));bottomBar.addView(timelineRow);
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){public void onStartTrackingTouch(SeekBar bar){cancelHoldSpeed();dragging=true;handler.removeCallbacks(hideControls);}public void onProgressChanged(SeekBar bar,int value,boolean user){if(user)time.setText("跳转到 "+clock(durationMs()*value/10000)+" / "+clock(durationMs()));}public void onStopTrackingTouch(SeekBar bar){dragging=false;seekTo(durationMs()*bar.getProgress()/10000);scheduleHide();}});
        bottomActions=new LinearLayout(this);bottomActions.setGravity(Gravity.CENTER_VERTICAL);bottomActions.addView(playbackRow,new LinearLayout.LayoutParams(-2,dp(56)));quickSpacer=new View(this);bottomActions.addView(quickSpacer,new LinearLayout.LayoutParams(0,1,1));
        quickRow=new LinearLayout(this);quickRow.setGravity(Gravity.CENTER);quickRow.setTag("playerQuickActions");
        addQuickAction("音轨","audio",()->tracks(false));
        addQuickAction("字幕","subtitle",this::subtitleOptions);
        quickSpeed=addQuickAction("倍速",null,this::speedSettings);
        quickFiles=addQuickAction("选集","files",this::chooseFile);
        rightActions=new LinearLayout(this);
        rightActions.setGravity(Gravity.CENTER_VERTICAL|Gravity.END);
        volumeAction=button(getString(R.string.player_volume),this::toggleMute);
        volumeAction.setTag("playerVolume");
        volumeAction.setOnLongClickListener(view->{showVolume(true);return true;});
        volumeAction.setOnHoverListener((view,event)->volumeHover(event));
        rightActions.addView(volumeAction);
        rightActions.addView(quickRow);
        fullscreenAction=button(getString(R.string.player_fullscreen),this::toggleFullscreen);
        fullscreenAction.setTag("playerFullscreen");
        rightActions.addView(fullscreenAction);
        bottomActions.addView(rightActions,new LinearLayout.LayoutParams(0,-2,1));
        bottomBar.addView(bottomActions);
        status=label("",NativeActionTokens.labelMediumSp());status.setTag("playbackStatus");status.setMaxLines(2);status.setEllipsize(TextUtils.TruncateAt.END);status.setGravity(Gravity.CENTER_VERTICAL);status.setPadding(dp(12),dp(8),dp(12),dp(8));status.setBackground(MediaStyle.surface(this,NativeActionTokens.surfaceContainerHigh(true),0,8));status.setOnClickListener(v->showDialog(new AlertDialog.Builder(this).setTitle("播放状态").setMessage(status.getText()).setPositiveButton("关闭",null)));status.setContentDescription("播放状态，点击查看完整信息");status.setVisibility(View.GONE);bottomBar.addView(status);
        bottomDock=new FrameLayout(this);
        bottomDock.setTag("playerControlPanel");
        bottomDock.setOutlineProvider(new android.view.ViewOutlineProvider(){
            @Override public void getOutline(View view,android.graphics.Outline outline){
                outline.setRoundRect(0,0,view.getWidth(),view.getHeight(),dp(12));
            }
        });
        backdrop=new PlaybackBackdrop(this);
        bottomDock.addView(backdrop,new FrameLayout.LayoutParams(-1,-1));
        bottomDock.addView(bottomBar,new FrameLayout.LayoutParams(-1,-2));
        overlay.addView(bottomDock,new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM));
        buildVideoFeedback();
        gestureHint=label("",17);gestureHint.setGravity(Gravity.CENTER);gestureHint.setPadding(dp(16),dp(12),dp(16),dp(12));gestureHint.setBackground(MediaStyle.surface(this,NativeActionTokens.surfaceContainerHigh(true),0,14));gestureHint.setVisibility(View.GONE);overlay.addView(gestureHint,new FrameLayout.LayoutParams(-2,-2,Gravity.CENTER));
        refreshPersonal();
        setContentView(root);
        if(Build.VERSION.SDK_INT>=30)getWindow().setDecorFitsSystemWindows(false);
        else getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE|View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        if(Build.VERSION.SDK_INT>=28){
            WindowManager.LayoutParams attributes=getWindow().getAttributes();
            attributes.layoutInDisplayCutoutMode=WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;getWindow().setAttributes(attributes);
        }
        root.setOnApplyWindowInsetsListener((view,insets)->{
            int left,right,top,bottom;
            if(Build.VERSION.SDK_INT>=30){
                android.graphics.Insets safe=insets.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());
                left=safe.left;right=safe.right;top=safe.top;bottom=safe.bottom;
            }else{
                left=insets.getSystemWindowInsetLeft();right=insets.getSystemWindowInsetRight();top=insets.getSystemWindowInsetTop();bottom=insets.getSystemWindowInsetBottom();
                if(Build.VERSION.SDK_INT>=28&&insets.getDisplayCutout()!=null){
                    android.view.DisplayCutout cutout=insets.getDisplayCutout();left=Math.max(left,cutout.getSafeInsetLeft());right=Math.max(right,cutout.getSafeInsetRight());
                    top=Math.max(top,cutout.getSafeInsetTop());bottom=Math.max(bottom,cutout.getSafeInsetBottom());
                }
            }
            overlay.setPadding(left+dp(8),top+dp(4),right+dp(8),bottom+dp(8));return insets;
        });
        root.addOnLayoutChangeListener((v,l,t,r,b,ol,ot,or,ob)->{
            handler.removeCallbacks(refreshSurfaces);handler.post(refreshSurfaces);
        });
        root.requestApplyInsets();
    }
    private void bookmarkMenu(){if(!requireLibrary("时间点书签"))return;playerOptions("时间点书签",new String[]{"添加当前时间点","查看 / 跳转书签"},new Runnable[]{this::addBookmark,this::showBookmarks});}
    private void chooseFile(){
        if(!requireLibrary("选集 / 文件"))return;
        if(work==null||navigationPending||filePicker!=null&&filePicker.isShowing())return;JSONArray files=work.optJSONArray("files");if(files==null||files.length()==0)return;
        final long workId=work.optLong("id");String[] names=new String[files.length()];int checked=-1;
        for(int i=0;i<names.length;i++){JSONObject item=files.optJSONObject(i);names[i]=EpisodeLabels.file(this,item,work.optString("kind").equals("series"),i+1);if(file!=null&&file.optLong("id")==item.optLong("id"))checked=i;}
        filePicker=showDialog(new AlertDialog.Builder(this).setTitle(R.string.episode_picker_title).setSingleChoiceItems(names,checked,(dialog,index)->{
            dialog.dismiss();long selected=files.optJSONObject(index).optLong("id");
            if(file!=null&&work!=null&&work.optLong("id")==workId&&file.optLong("id")==selected&&(player!=null||bridge!=null))return;
            load(workId,selected);
        }).setNegativeButton(R.string.global_shuffle_cancel,null));
        final AlertDialog shown=filePicker;shown.setOnDismissListener(dialog->{if(filePicker==shown)filePicker=null;});
    }
    private void buildVideoFeedback(){
        playbackFeedback=new PlaybackIconButton(this,"play","");
        playbackFeedback.setTag("playerPlaybackFeedback");
        playbackFeedback.setGlyphSize(32);
        playbackFeedback.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        playbackFeedback.setClickable(false);
        playbackFeedback.setFocusable(false);
        playbackFeedback.setBackground(MediaStyle.surface(this,PlayerChrome.alpha(android.graphics.Color.BLACK,150),0,36));
        playbackFeedback.setVisibility(View.GONE);
        overlay.addView(playbackFeedback,new FrameLayout.LayoutParams(dp(72),dp(72),Gravity.CENTER));
        loadingIndicator=new com.google.android.material.progressindicator.CircularProgressIndicator(
            new android.view.ContextThemeWrapper(this,R.style.LumenNativeActionsDark));
        loadingIndicator.setIndicatorColor(android.graphics.Color.WHITE);
        loadingIndicator.setIndicatorSize(dp(40));
        loadingIndicator.setContentDescription(getString(R.string.player_buffering));
        loadingIndicator.setTag("playerBuffering");
        loadingIndicator.setIndeterminate(true);
        loadingIndicator.setVisibility(View.INVISIBLE);
        root.addView(loadingIndicator,new FrameLayout.LayoutParams(dp(56),dp(56),Gravity.CENTER));

        seekPreview=new FrameLayout(this);
        seekPreview.setTag("playerSeekPreview");
        LinearLayout content=new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setGravity(Gravity.CENTER_HORIZONTAL);
        content.setPadding(dp(8),dp(4),dp(8),dp(4));
        content.setBackground(PlayerChrome.overlayPanel(this,238));
        previewImage=new ImageView(this);
        previewImage.setScaleType(ImageView.ScaleType.CENTER_CROP);
        previewImage.setVisibility(View.GONE);
        content.addView(previewImage,new LinearLayout.LayoutParams(-1,dp(80)));
        previewTime=label("",NativeActionTokens.labelMediumSp());
        previewTime.setGravity(Gravity.CENTER);
        previewTime.setMinHeight(dp(24));
        content.addView(previewTime,new LinearLayout.LayoutParams(-1,-2));
        seekPreview.addView(content,new FrameLayout.LayoutParams(-1,-1));
        seekPreview.setVisibility(View.GONE);
        seekPreview.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        overlay.addView(seekPreview,new FrameLayout.LayoutParams(dp(104),dp(32)));
        previewRequests=new ImageRequests(new android.util.LruCache<String,android.graphics.Bitmap>(8));

        volumePopup=new FrameLayout(this);
        volumePopup.setTag("playerVolumeSlider");
        volumePopup.setBackground(PlayerChrome.overlayPanel(this,238));
        volumeSlider=new SeekBar(this);
        volumeSlider.setContentDescription(getString(R.string.player_volume));
        volumeSlider.setPadding(dp(12),0,dp(12),0);
        volumeSlider.setOnHoverListener((view,event)->volumeHover(event));
        volumeSlider.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onStartTrackingTouch(SeekBar slider){trackingVolume=true;handler.removeCallbacks(hideControls);handler.removeCallbacks(hideVolume);}
            public void onProgressChanged(SeekBar slider,int value,boolean fromUser){
                if(!fromUser)return;
                android.media.AudioManager manager=volumeAudio();
                int stream=android.media.AudioManager.STREAM_MUSIC;
                if(value>0&&manager.isStreamMute(stream))manager.adjustStreamVolume(stream,android.media.AudioManager.ADJUST_UNMUTE,0);
                manager.setStreamVolume(stream,value,0);
                refreshVolume();
            }
            public void onStopTrackingTouch(SeekBar slider){trackingVolume=false;scheduleHide();if(!pointerOverVolume)handler.postDelayed(hideVolume,1000);}
        });
        volumePopup.addView(volumeSlider,new FrameLayout.LayoutParams(-1,-1));
        volumePopup.setVisibility(View.GONE);
        overlay.addView(volumePopup,new FrameLayout.LayoutParams(dp(160),dp(48)));
    }
    private final Runnable loadTimelineImage=()->{
        if(!previewPath.isEmpty()&&api!=null&&seekPreview.getVisibility()==View.VISIBLE)
            previewRequests.load(api,previewImage,previewPath);
    };
    private void showSeekPreview(float x,float fraction){
        if(!controlsVisible||seekPreview==null)return;
        long duration=durationMs();
        if(duration<=0&&file!=null)duration=(long)(file.optDouble("duration",0)*1000);
        if(duration<=0)return;
        long moment=Math.round(duration*fraction);
        String path=seekPreviewPath(moment);
        boolean hasPreview=!path.isEmpty();
        if(!path.equals(previewPath)){
            previewRequests.release(previewImage);
            previewImage.setImageDrawable(null);
            previewPath=path;
            handler.removeCallbacks(loadTimelineImage);
            if(hasPreview&&api!=null){
                if(path.contains("/preview?"))handler.postDelayed(loadTimelineImage,180);
                else previewRequests.load(api,previewImage,path);
            }
        }
        previewImage.setVisibility(hasPreview?View.VISIBLE:View.GONE);
        previewTime.setText(clock(moment));
        positionAbove(seekPreview,seek,x,dp(hasPreview?160:104),dp(hasPreview?112:32));
        seekPreview.setVisibility(View.VISIBLE);
    }
    private String seekPreviewPath(long moment){
        if(work==null||file==null||api==null)return "";
        JSONArray bookmarks=work.optJSONArray("bookmarks");
        if(bookmarks==null)bookmarks=new JSONArray();
        long fileId=file.optLong("id");
        for(int i=0;i<bookmarks.length();i++){
            JSONObject item=bookmarks.optJSONObject(i);
            if(item!=null&&item.optLong("file_id")==fileId&&!item.isNull("image")
                &&Math.abs(item.optDouble("position",-1000)*1000-moment)<=750)return item.optString("image");
        }
        String route=file.optString("preview","");
        return route.equals("/api/files/"+fileId+"/preview")?route+"?second="+Math.max(0,moment/1000):"";
    }
    private void hideSeekPreview(){
        handler.removeCallbacks(loadTimelineImage);
        if(seekPreview==null)return;
        seekPreview.setVisibility(View.GONE);
        if(!previewPath.isEmpty()){
            previewRequests.release(previewImage);
            previewImage.setImageDrawable(null);
            previewPath="";
        }
    }
    private void positionAbove(View popup,View anchor,float x,int width,int height){
        int[] parentAt=new int[2],anchorAt=new int[2];
        overlay.getLocationInWindow(parentAt);
        anchor.getLocationInWindow(anchorAt);
        FrameLayout.LayoutParams size=new FrameLayout.LayoutParams(width,height,Gravity.TOP|Gravity.LEFT);
        int left=Math.round(anchorAt[0]-parentAt[0]+x-width/2f)-overlay.getPaddingLeft();
        int limit=overlay.getWidth()-overlay.getPaddingLeft()-overlay.getPaddingRight()-width;
        size.leftMargin=Math.max(0,Math.min(left,limit));
        size.topMargin=Math.max(0,anchorAt[1]-parentAt[1]-overlay.getPaddingTop()-height-dp(4));
        popup.setLayoutParams(size);
    }
    private void refreshBufferingIndicator(){
        if(loadingIndicator==null)return;
        boolean loading=buffering&&playbackNotice!=Notice.ERROR;
        if(loading&&playbackFeedback!=null){
            handler.removeCallbacks(endFeedback);
            playbackFeedback.animate().cancel();
            playbackFeedback.setVisibility(View.GONE);
        }
        loadingIndicator.setVisibility(loading?View.VISIBLE:View.INVISIBLE);
    }
    private void showPlaybackFeedback(boolean playing){
        if(playbackFeedback==null)return;
        handler.removeCallbacks(endFeedback);
        playbackFeedback.animate().cancel();
        playbackFeedback.setSymbol(playing?"play":"pause","");
        playbackFeedback.setAlpha(0);
        playbackFeedback.setVisibility(View.VISIBLE);
        playbackFeedback.animate().alpha(1).setDuration(100).start();
        handler.postDelayed(endFeedback,400);
    }
    private void queueBackdropSample(long delayMs){
        handler.removeCallbacks(sampleBackdrop);
        if(started&&controlsVisible&&!portraitControls&&!holdSpeed.active()){
            // A layout pass may ask for an immediate readback while the release ramp is running.
            long delay=holdSpeed.ownsDecoder()?Math.max(BACKDROP_SAMPLE_INTERVAL_MS,delayMs):delayMs;
            handler.postDelayed(sampleBackdrop,delay);
        }
    }
    private void updateBackdrop(){
        if(!started||!controlsVisible||portraitControls||holdSpeed.active()||player==null)return;
        backdrop.sample(usesGlVideo()?vrVideo:video,handler);
        if(Boolean.TRUE.equals(chromePlaying))handler.postDelayed(sampleBackdrop,BACKDROP_SAMPLE_INTERVAL_MS);
    }
    private void handleVideoTap(View view,MotionEvent event){
        long delta=event.getEventTime()-lastTapTime;
        int slop=android.view.ViewConfiguration.get(this).getScaledDoubleTapSlop();
        boolean doubleTap=lastTapTime>0&&delta>=40&&delta<=android.view.ViewConfiguration.getDoubleTapTimeout()
            &&Math.hypot(event.getX()-lastTapX,event.getY()-lastTapY)<=slop;
        if(doubleTap){lastTapTime=0;toggleFullscreen();return;}
        lastTapTime=event.getEventTime();
        lastTapX=event.getX();lastTapY=event.getY();
        view.performClick();
    }
    private android.media.AudioManager volumeAudio(){
        return audio!=null?audio:(android.media.AudioManager)getSystemService(AUDIO_SERVICE);
    }
    private void changeVolume(int direction){
        volumeAudio().adjustStreamVolume(android.media.AudioManager.STREAM_MUSIC,direction,0);
        refreshVolume();
    }
    private void toggleMute(){
        changeVolume(android.media.AudioManager.ADJUST_TOGGLE_MUTE);
    }
    private boolean volumeHover(MotionEvent event){
        pointerOverVolume=event.getActionMasked()!=MotionEvent.ACTION_HOVER_EXIT;
        handler.removeCallbacks(hideVolume);
        if(pointerOverVolume)showVolume(true);
        else if(!trackingVolume)handler.postDelayed(hideVolume,250);
        return false;
    }
    private void showVolume(boolean show){
        if(volumePopup==null)return;
        handler.removeCallbacks(hideVolume);
        if(!show||!controlsVisible||volumeAction.getVisibility()!=View.VISIBLE){
            volumePopup.setVisibility(View.GONE);
            pointerOverVolume=false;
            trackingVolume=false;
            return;
        }
        refreshVolume();
        positionAbove(volumePopup,volumeAction,volumeAction.getWidth()/2f,dp(160),dp(48));
        volumePopup.setVisibility(View.VISIBLE);
    }
    private void refreshVolume(){
        if(volumeAction==null)return;
        android.media.AudioManager manager=volumeAudio();
        int stream=android.media.AudioManager.STREAM_MUSIC;
        boolean mute=manager.isStreamMute(stream);
        volumeAction.setText(showLandscapeLabels?getString(R.string.player_volume):"");
        volumeAction.setContentDescription(getString(mute?R.string.player_unmute:R.string.player_mute));
        volumeAction.setTooltipText(volumeAction.getContentDescription());
        PlayerChrome.panelAction(volumeAction,mute?"muted":"volume");
        if(volumeSlider!=null){
            volumeSlider.setMax(manager.getStreamMaxVolume(stream));
            if(!trackingVolume)volumeSlider.setProgress(mute?0:manager.getStreamVolume(stream));
        }
    }
    private void toggleFullscreen(){
        setPlayerImmersive(!immersive);
        showControls(true,true);
    }
    private void refreshFullscreen(){
        if(fullscreenAction==null)return;
        fullscreenAction.setText(showLandscapeLabels?getString(R.string.player_fullscreen):"");
        fullscreenAction.setContentDescription(getString(immersive?R.string.player_exit_fullscreen:R.string.player_fullscreen));
        fullscreenAction.setTooltipText(fullscreenAction.getContentDescription()+" · F");
        PlayerChrome.panelAction(fullscreenAction,immersive?"exit-fullscreen":"fullscreen");
    }
    private boolean keyboardShortcut(KeyEvent event){
        if(!event.isFromSource(android.view.InputDevice.SOURCE_KEYBOARD)
            ||event.isFromSource(android.view.InputDevice.SOURCE_GAMEPAD)||event.isFromSource(android.view.InputDevice.SOURCE_DPAD))return false;
        int key=event.getKeyCode();
        if(vrMarks!=null||vrEnabled&&vrVideo!=null&&vrVideo.timelineVisible()&&key==KeyEvent.KEYCODE_DPAD_DOWN)return false;
        boolean supported=key==KeyEvent.KEYCODE_SPACE||key==KeyEvent.KEYCODE_DPAD_LEFT||key==KeyEvent.KEYCODE_DPAD_RIGHT
            ||key==KeyEvent.KEYCODE_DPAD_UP||key==KeyEvent.KEYCODE_DPAD_DOWN||key==KeyEvent.KEYCODE_F
            ||key==KeyEvent.KEYCODE_M||key==KeyEvent.KEYCODE_ESCAPE;
        boolean shortcut=supported&&event.hasNoModifiers();
        if(event.getAction()==KeyEvent.ACTION_DOWN&&(!vrEnabled||shortcut))showControls(true,true);
        if(!shortcut)return false;
        if(event.getAction()!=KeyEvent.ACTION_DOWN)return true;
        if(event.getRepeatCount()>0&&(key==KeyEvent.KEYCODE_SPACE||key==KeyEvent.KEYCODE_F||key==KeyEvent.KEYCODE_M||key==KeyEvent.KEYCODE_ESCAPE))return true;
        switch(key){
            case KeyEvent.KEYCODE_SPACE:performAction(ControllerBindings.Action.TOGGLE);break;
            case KeyEvent.KEYCODE_DPAD_LEFT:performAction(ControllerBindings.Action.BACKWARD);break;
            case KeyEvent.KEYCODE_DPAD_RIGHT:performAction(ControllerBindings.Action.FORWARD);break;
            case KeyEvent.KEYCODE_DPAD_UP:changeVolume(android.media.AudioManager.ADJUST_RAISE);break;
            case KeyEvent.KEYCODE_DPAD_DOWN:changeVolume(android.media.AudioManager.ADJUST_LOWER);break;
            case KeyEvent.KEYCODE_F:toggleFullscreen();break;
            case KeyEvent.KEYCODE_M:toggleMute();break;
            case KeyEvent.KEYCODE_ESCAPE:if(immersive)setPlayerImmersive(false);break;
        }
        return true;
    }
    private void videoTap(){showControls(!controlsVisible);}
    private void cancelHoldSpeed(){
        handler.removeCallbacks(beginHoldSpeed);
        if(!holdSpeed.ownsDecoder())return;
        holdSpeed.end();
        showChromeAfterHold();
    }
    private void showChromeAfterHold(){
        if(overlay==null||smallWindow())return;
        overlay.setVisibility(View.VISIBLE);
        scheduleHide();
        queueBackdropSample(BACKDROP_SAMPLE_INTERVAL_MS);
    }
    private void arrangePlayerControls(int width,int height){
        if(overlay==null||bottomBar==null||personalRow==null||timelineRow==null)return;
        if(smallWindow()){
            if(video.getLayoutParams().height!=FrameLayout.LayoutParams.MATCH_PARENT){
                video.setLayoutParams(new FrameLayout.LayoutParams(-1,-1));
                vrVideo.setLayoutParams(new FrameLayout.LayoutParams(-1,-1));
            }
            return;
        }
        int w=Math.max(1,width-overlay.getPaddingLeft()-overlay.getPaddingRight()),h=Math.max(1,height-overlay.getPaddingTop()-overlay.getPaddingBottom());float font=getResources().getConfiguration().fontScale;boolean portrait=h>w&&!vrEnabled;
        if(w==controlWidth&&h==controlHeight&&font==controlFont&&portrait==portraitControls)return;controlWidth=w;controlHeight=h;controlFont=font;portraitControls=portrait;
        refreshViewingActions();
        boolean shortWindow=h<dp(280),large=font>1.35f;
        topBookmark.setVisibility(View.GONE);rotate.setVisibility(portrait?View.VISIBLE:View.GONE);portraitInfo.setVisibility(portrait&&controlsVisible?View.VISIBLE:View.GONE);portraitHoldHint.setVisibility(portrait&&controlsVisible?View.VISIBLE:View.GONE);
        boolean compactNotice=playbackNotice!=Notice.NONE&&!portrait&&h<dp(380);
        boolean tinyNotice=compactNotice&&h<dp(240);
        boolean clockAbove=portrait?large:w<dp(460);
        int panelWidth=portrait?w:Math.min(dp(960),Math.round(w*.92f));
        showLandscapeLabels=!portrait&&w>=dp(1100);
        int toolWidth=dp(showLandscapeLabels?64:48);
        int quickHeight=dp(portrait?(large?80:56):48);
        boolean showNavigation=!portrait&&panelWidth>=dp(660);
        boolean showQuickActions=!shortWindow&&(portrait||panelWidth>=dp(500));
        boolean showBottomActions=!(shortWindow&&portrait||compactNotice);
        int timelineHeight=tinyNotice?0:dp(clockAbove?72:48);
        int noticeHeight=playbackNotice==Notice.NONE?0:dp(large?80:56);
        int panelHeight=timelineHeight+(showBottomActions?quickHeight:0)+dp(portrait?12:4);
        int bottomHeight=panelHeight+dp(portrait?0:16)+noticeHeight;

        noticePause.setVisibility(compactNotice?View.VISIBLE:View.GONE);
        quickSpacer.setVisibility(portrait?View.GONE:View.VISIBLE);
        playbackRow.setVisibility(portrait?View.GONE:View.VISIBLE);
        ViewGroup.LayoutParams transportSize=playbackRow.getLayoutParams();
        transportSize.height=quickHeight;
        playbackRow.setLayoutParams(transportSize);
        bottomActions.setVisibility(showBottomActions?View.VISIBLE:View.GONE);
        timelineRow.setVisibility(tinyNotice?View.GONE:View.VISIBLE);
        arrangeQuickActions(portrait,showQuickActions,toolWidth,quickHeight);
        topBar.setBackground(shade(true,!portrait));
        arrangeTimeline(portrait,clockAbove,panelWidth);
        layoutPlaybackNotice(portrait,panelWidth,panelHeight,noticeHeight);
        int videoHeight=portrait?Math.round(width*9f/16):height;
        int videoTop=portrait?Math.max(overlay.getPaddingTop()+dp(80),Math.round((height-videoHeight)*.30f)):0;
        if(portrait)videoTop=Math.min(videoTop,Math.max(overlay.getPaddingTop()+dp(64),height-videoHeight-bottomHeight-dp(64)));
        FrameLayout.LayoutParams viewport=new FrameLayout.LayoutParams(-1,videoHeight,Gravity.TOP);viewport.topMargin=videoTop;video.setLayoutParams(viewport);FrameLayout.LayoutParams filteredViewport=new FrameLayout.LayoutParams(-1,videoHeight,Gravity.TOP);filteredViewport.topMargin=videoTop;vrVideo.setLayoutParams(filteredViewport);
        if(portrait){
            FrameLayout.LayoutParams transport=new FrameLayout.LayoutParams(-1,dp(64),Gravity.TOP);
            transport.topMargin=videoTop+videoHeight/2-dp(32)-overlay.getPaddingTop();
            transportControls.setLayoutParams(transport);
        }
        transportControls.setVisibility(controlsVisible&&portrait?View.VISIBLE:View.GONE);
        FrameLayout.LayoutParams hint=new FrameLayout.LayoutParams(-2,-2,Gravity.TOP|Gravity.CENTER_HORIZONTAL);hint.topMargin=Math.max(dp(68),videoTop-overlay.getPaddingTop()-dp(60));portraitHoldHint.setLayoutParams(hint);
        int railWidth=dp(large?76:64);FrameLayout.LayoutParams info=new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM);info.leftMargin=dp(4);info.rightMargin=railWidth+dp(8);info.bottomMargin=bottomHeight+dp(8);portraitInfo.setLayoutParams(info);
        personalRow.setOrientation(LinearLayout.VERTICAL);FrameLayout.LayoutParams personal=new FrameLayout.LayoutParams(railWidth,-2,Gravity.BOTTOM|Gravity.END);personal.bottomMargin=bottomHeight+dp(16);personalRow.setLayoutParams(personal);personalRow.setVisibility(portrait&&controlsVisible?View.VISIBLE:View.GONE);
        railBookmark.setVisibility(large?View.GONE:View.VISIBLE);railMore.setVisibility(View.VISIBLE);
        arrangePersonalActions(portrait,large,w);
        stylePlayerPersonal();
        previousVideo.setVisibility(showNavigation?View.VISIBLE:View.GONE);nextVideo.setVisibility(showNavigation?View.VISIBLE:View.GONE);
        for(int i=0;i<playbackRow.getChildCount();i++){
            PlaybackIconButton control=(PlaybackIconButton)playbackRow.getChildAt(i);
            control.setGlyphSize(control==pause?28:22);
            control.setLayoutParams(new LinearLayout.LayoutParams(dp(48),dp(48)));
        }
        int vrHeight=dp(large?104:64);vrToolbarFits=h>=bottomHeight+vrHeight+dp(68);for(int i=0;i<vrBar.getChildCount();i++)vrBar.getChildAt(i).setLayoutParams(new LinearLayout.LayoutParams(0,vrHeight,1));FrameLayout.LayoutParams vr=new FrameLayout.LayoutParams(Math.min(dp(430),Math.max(dp(280),w-dp(32))),vrHeight,Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL);vr.bottomMargin=bottomHeight+dp(16);vrBar.setLayoutParams(vr);vrBar.setVisibility(vrEnabled&&controlsVisible&&vrToolbarFits?View.VISIBLE:View.GONE);
        time.setVisibility(View.VISIBLE);
        status.setVisibility(controlsVisible&&playbackNotice!=Notice.NONE?View.VISIBLE:View.GONE);
        if(!portrait&&controlsVisible)queueBackdropSample(0);
    }
    private void arrangeQuickActions(boolean portrait,boolean showQuickActions,int width,int height){
        int gap=dp(8);
        rightActions.setLayoutParams(new LinearLayout.LayoutParams(portrait?0:-2,-2,portrait?1:0));
        quickRow.setVisibility(showQuickActions?View.VISIBLE:View.GONE);
        LinearLayout.LayoutParams tools=new LinearLayout.LayoutParams(portrait?-1:-2,-2);
        if(!portrait&&showQuickActions)tools.setMarginStart(gap);
        quickRow.setLayoutParams(tools);
        String[] labels={"音轨","字幕","倍速","选集"};
        String[] icons={"audio","subtitle","speed","files"};
        for(int i=0;i<quickRow.getChildCount();i++){
            Button control=(Button)quickRow.getChildAt(i);
            LinearLayout.LayoutParams size=new LinearLayout.LayoutParams(portrait?0:width,height,portrait?1:0);
            if(!portrait&&i>0)size.setMarginStart(gap);
            control.setLayoutParams(size);
            control.setText(portrait||showLandscapeLabels?labels[i]:"");
            control.setTooltipText(labels[i]);
            if(portrait)PlayerChrome.quiet(control,i==2?null:icons[i],true);
            else PlayerChrome.panelAction(control,icons[i]);
        }
        refreshQuickSpeed();
        volumeAction.setVisibility(portrait?View.GONE:View.VISIBLE);
        fullscreenAction.setVisibility(portrait?View.GONE:View.VISIBLE);
        volumeAction.setLayoutParams(new LinearLayout.LayoutParams(width,height));
        LinearLayout.LayoutParams full=new LinearLayout.LayoutParams(width,height);
        full.setMarginStart(gap);
        fullscreenAction.setLayoutParams(full);
        refreshVolume();
        refreshFullscreen();
    }

    private void layoutPlaybackNotice(boolean portrait,int width,int panelHeight,int height){
        ViewGroup target=portrait?bottomBar:overlay;
        if(status.getParent()!=target){
            ((ViewGroup)status.getParent()).removeView(status);
            target.addView(status);
        }
        if(portrait)status.setLayoutParams(new LinearLayout.LayoutParams(-1,height));
        else {
            FrameLayout.LayoutParams size=new FrameLayout.LayoutParams(width,height,Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL);
            size.bottomMargin=panelHeight+dp(24);
            status.setLayoutParams(size);
        }
    }

    private void arrangeTimeline(boolean portrait,boolean clockAbove,int panelWidth){
        bottomBar.setBackground(portrait?shade(false,false):PlayerChrome.overlayPanel(this,140));
        bottomBar.setPadding(dp(portrait?8:12),dp(portrait?8:2),dp(portrait?8:12),dp(portrait?4:2));
        bottomDock.setClipToOutline(!portrait);
        backdrop.setVisibility(portrait?View.GONE:View.VISIBLE);
        FrameLayout.LayoutParams dock=new FrameLayout.LayoutParams(portrait?-1:panelWidth,-2,Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL);
        if(!portrait)dock.bottomMargin=dp(16);
        bottomDock.setLayoutParams(dock);
        seek.landscape(!portrait,new PlaybackSeekBar.Preview(){
            public void position(float x,float fraction){showSeekPreview(x,fraction);}
            public void hide(){hideSeekPreview();}
        });
        timelineRow.setOrientation(clockAbove?LinearLayout.VERTICAL:LinearLayout.HORIZONTAL);
        if((timelineRow.indexOfChild(time)==0)!=clockAbove){
            timelineRow.removeView(time);
            timelineRow.addView(time,clockAbove?0:timelineRow.getChildCount());
        }
        time.setTextSize(portrait?NativeActionTokens.labelSmallSp():NativeActionTokens.labelMediumSp());
        time.setTextColor(portrait?PlayerChrome.text():android.graphics.Color.WHITE);
        time.setFontFeatureSettings(portrait?null:"'tnum'");
        time.setGravity((clockAbove?Gravity.START:Gravity.END)|Gravity.CENTER_VERTICAL);
        time.setMaxLines(portrait?2:1);
        time.setEllipsize(portrait?null:TextUtils.TruncateAt.END);
        time.setPaddingRelative(!portrait&&!clockAbove?dp(12):0,0,0,0);
        time.setLayoutParams(new LinearLayout.LayoutParams(clockAbove?-1:-2,-2));
        seek.setLayoutParams(new LinearLayout.LayoutParams(clockAbove?-1:0,dp(48),clockAbove?0:1));
    }
    private void arrangePersonalActions(boolean portrait,boolean large,int availableWidth){

        LinearLayout destination=portrait?personalRow:landscapePersonal;
        if(personalFavorite.getParent()!=destination){
            ((LinearLayout)personalFavorite.getParent()).removeView(personalFavorite);
            ((LinearLayout)personalRating.getParent()).removeView(personalRating);
            if(!portrait)landscapePersonal.addView(personalLike);
            else landscapePersonal.removeView(personalLike);
            destination.addView(personalFavorite,portrait?0:destination.getChildCount());
            destination.addView(personalRating,portrait?1:destination.getChildCount());
        }
        int railHeight=dp(large?72:64);
        for(Button action:new Button[]{railBookmark,railMore})action.setLayoutParams(new LinearLayout.LayoutParams(-1,railHeight));
        int width=portrait?-1:dp(availableWidth<dp(360)?48:availableWidth>=dp(600)||large?72:64);
        int primaryWidth=dp(48)*(3+(panoramaWindow?1:0)+(noticePause.getVisibility()==View.VISIBLE?1:0));
        boolean fits=availableWidth>=dp(620)||availableWidth>=primaryWidth+3*width;
        landscapePersonal.setVisibility(!portrait&&!externalPlayback&&fits?View.VISIBLE:View.GONE);
        int height=portrait?railHeight:dp(large?64:48);
        LinearLayout.LayoutParams group=new LinearLayout.LayoutParams(-2,dp(large?64:48));
        group.setMarginEnd(availableWidth>=dp(480)?dp(8):0);
        landscapePersonal.setLayoutParams(group);
        for(Button action:new Button[]{personalLike,personalFavorite,personalRating})action.setLayoutParams(new LinearLayout.LayoutParams(width,height));
    }
    private void stylePlayerPersonal(){
        if(personalRow==null)return;
        stylePersonalAction(personalLike,"like");
        stylePersonalAction(personalFavorite,"heart");
        stylePersonalAction(personalRating,"star");
        stylePersonalAction(railBookmark,"bookmark");
        stylePersonalAction(railMore,"more");
    }
    private void stylePersonalAction(Button action,String symbol){
        boolean landscape=action.getParent()==landscapePersonal;
        PlayerChrome.quiet(action,symbol,true);
        action.setTextSize(landscape&&controlWidth>=dp(480)?NativeActionTokens.labelMediumSp():NativeActionTokens.labelSmallSp());
        if(landscape){
            action.setPaddingRelative(dp(4),dp(2),dp(4),dp(2));
            action.setTooltipText(action.getContentDescription());
        }
    }
    private void updatePortraitInfo(){
        if(portraitTitle==null)return;
        if(externalPlayback){portraitTitle.setText(externalSource==null?"外部视频":externalSource.title());portraitMeta.setText("外部视频 · "+(externalSource!=null&&externalSource.isNetwork()?"网络直连播放":"本机独立播放"));return;}
        if(work==null)return;portraitTitle.setText(work.optString("title"));
        String kind=work.optString("kind"),category=kind.equals("series")?"剧集":kind.equals("vr")?"VR":kind.equals("fans")?"Fans 视频":kind.equals("other")?"其他视频":kind.equals("music")?"音乐":kind.equals("movie")?"电影":"视频";
        StringBuilder metadata=new StringBuilder(category);
        String release=MediaDates.label(work);
        if(!release.isEmpty())metadata.append(" · ").append(release);
        if(file!=null){int pixelHeight=file.optInt("height");if(pixelHeight>0)metadata.append(" · ").append(pixelHeight).append('P');long bytes=file.optLong("size");if(bytes>0)metadata.append(String.format(java.util.Locale.ROOT," · %.1f GB",bytes/1073741824.0));if(kind.equals("series"))metadata.append(" · S").append(file.optInt("season")).append(" E").append(file.optInt("episode"));}
        portraitMeta.setText(metadata.toString());
    }
    private boolean playbackTouch(View view,MotionEvent event){
        switch(event.getActionMasked()){
            case MotionEvent.ACTION_DOWN:
                swipeX=event.getX();swipeY=event.getY();swipeStart=player==null?0:positionMs();swipeTarget=swipeStart;
                swipeSeeking=false;swipeCancelled=false;holdActivated=false;cancelHoldSpeed();handler.removeCallbacks(hideControls);
                if(event.getX()>dp(20)&&event.getX()<view.getWidth()-dp(20)&&event.getY()>dp(80)&&event.getY()<view.getHeight()-dp(112))handler.postDelayed(beginHoldSpeed,400);return true;
            case MotionEvent.ACTION_POINTER_DOWN:
                cancelHoldSpeed();swipeCancelled=true;swipeSeeking=false;gestureHint.setVisibility(View.GONE);return true;
            case MotionEvent.ACTION_MOVE:
                if(swipeCancelled||event.getPointerCount()!=1)return true;
                float dx=event.getX()-swipeX,dy=event.getY()-swipeY;
                if(Math.hypot(dx,dy)>android.view.ViewConfiguration.get(this).getScaledTouchSlop()){handler.removeCallbacks(beginHoldSpeed);if(holdActivated){cancelHoldSpeed();swipeCancelled=true;return true;}}
                if(!swipeSeeking&&SeekGesture.horizontal(dx,dy,android.view.ViewConfiguration.get(this).getScaledTouchSlop()))swipeSeeking=true;
                if(swipeSeeking){
                    swipeTarget=SeekGesture.target(swipeStart,durationMs(),dx,view.getWidth());
                    gestureHint.setText(player!=null&&player.isSeekable()?(swipeTarget>=swipeStart?"快进 ":"后退 ")+clock(Math.abs(swipeTarget-swipeStart))+"\n"+clock(swipeTarget)+" / "+clock(durationMs()):"当前视频暂不可跳转");
                    handler.removeCallbacks(hideGesture);gestureHint.setVisibility(View.VISIBLE);
                }
                return true;
            case MotionEvent.ACTION_UP:
                handler.removeCallbacks(beginHoldSpeed);
                if(holdActivated){
                    holdActivated=false;swipeSeeking=false;
                    holdSpeed.release();showChromeAfterHold();return true;
                }
                if(swipeSeeking&&!swipeCancelled){seekTo(swipeTarget);handler.postDelayed(hideGesture,700);showControls(true);}
                else if(!swipeCancelled&&Math.hypot(event.getX()-swipeX,event.getY()-swipeY)<android.view.ViewConfiguration.get(this).getScaledTouchSlop())handleVideoTap(view,event);
                swipeSeeking=false;scheduleHide();return true;
            case MotionEvent.ACTION_CANCEL:
                cancelHoldSpeed();swipeCancelled=true;swipeSeeking=false;gestureHint.setVisibility(View.GONE);scheduleHide();return true;
            default:return true;
        }
    }
    private boolean canHideChrome(){
        return Boolean.TRUE.equals(chromePlaying)&&playbackNotice!=Notice.ERROR&&!portraitControls
            &&!holdSpeed.active()&&playbackDialogs==0&&!personalDialogOpen&&personalPending.isEmpty()
            &&!dragging&&!trackingVolume;
    }
    private void scheduleHide(){
        handler.removeCallbacks(hideControls);
        if(controlsVisible&&canHideChrome())handler.postDelayed(hideControls,3000);
    }
    private void showControls(boolean visible){showControls(visible,false);}
    private void showControls(boolean visible,boolean fade){
        if(visible)closeVrMarks();
        if(smallWindow())visible=false;
        boolean changed=controlsVisible!=visible;
        controlsVisible=visible;
        refreshGaze();
        if(changed||!fade){
            setChromeView(topBar,visible,fade&&changed);
            setChromeView(bottomDock,visible,fade&&changed);
        }
        if(bottomBar!=null)bottomBar.setVisibility(visible||fade?View.VISIBLE:View.GONE);
        if(personalRow!=null)personalRow.setVisibility(visible&&portraitControls?View.VISIBLE:View.GONE);
        if(portraitHoldHint!=null)portraitHoldHint.setVisibility(visible&&portraitControls?View.VISIBLE:View.GONE);
        if(portraitInfo!=null)portraitInfo.setVisibility(visible&&portraitControls?View.VISIBLE:View.GONE);
        if(transportControls!=null)transportControls.setVisibility(visible&&portraitControls?View.VISIBLE:View.GONE);
        if(vrBar!=null)vrBar.setVisibility(visible&&vrEnabled&&vrToolbarFits?View.VISIBLE:View.GONE);
        if(status!=null)status.setVisibility(visible&&playbackNotice!=Notice.NONE?View.VISIBLE:View.GONE);
        if(visible){
            scheduleHide();
            if(changed){refreshVolume();queueBackdropSample(0);}
        }
        else {
            handler.removeCallbacks(hideControls);
            handler.removeCallbacks(sampleBackdrop);
            hideSeekPreview();
            showVolume(false);
        }
    }
    private void setChromeView(View view,boolean visible,boolean fade){
        if(view==null)return;
        view.animate().cancel();
        if(!fade){
            view.setAlpha(1);
            view.setVisibility(visible?View.VISIBLE:View.GONE);
            return;
        }
        if(visible){
            if(view.getVisibility()!=View.VISIBLE)view.setAlpha(0);
            view.setVisibility(View.VISIBLE);
        }
        view.animate().alpha(visible?1:0).setDuration(200).withEndAction(()->{
            if(!visible&&!controlsVisible)view.setVisibility(View.GONE);
        }).start();
    }
    private void setPlayerImmersive(boolean enabled){
        immersive=enabled;
        if(Build.VERSION.SDK_INT>=30){
            WindowInsetsController bars=getWindow().getInsetsController();
            if(bars!=null){bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                if(enabled)bars.hide(WindowInsets.Type.systemBars());else bars.show(WindowInsets.Type.systemBars());}
        }else getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE|View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN|View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION|
            (enabled?View.SYSTEM_UI_FLAG_FULLSCREEN|View.SYSTEM_UI_FLAG_HIDE_NAVIGATION|View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY:0));
        root.requestApplyInsets();
        if(fullscreenAction!=null)refreshFullscreen();
    }
    private void refreshPersonal(){
        if(personalRating==null)return;
        if(externalPlayback){for(Button control:new Button[]{personalRating,personalFavorite,personalLike,personalDisliked,railBookmark,topBookmark,quickFiles,previousVideo,nextVideo})if(control!=null){control.setEnabled(false);control.setContentDescription("仅媒体库影片可用");}stylePlayerPersonal();updatePortraitInfo();return;}
        boolean available=work!=null&&file!=null;
        boolean enabled=available&&!personalPending.contains(work.optLong("id"));
        for(Button control:new Button[]{personalRating,personalFavorite,personalLike,personalDisliked})if(control!=null)control.setEnabled(enabled);
        if(!available)return;
        personalRating.setSelected(!work.isNull("rating"));personalRating.setText(work.isNull("rating")?"评分":work.optInt("rating")+" 分");
        personalRating.setContentDescription(work.isNull("rating")?getString(R.string.personal_rating_unset):getString(R.string.personal_rating_value,work.optInt("rating")));
        boolean liked=work.optInt("liked")==1,favorite=work.optInt("favorite")==1;
        personalLike.setSelected(liked);
        personalLike.setContentDescription(getString(liked?R.string.player_unlike:R.string.player_like));
        personalFavorite.setSelected(favorite);
        personalFavorite.setText(favorite?"已收藏":"收藏");
        personalFavorite.setContentDescription(favorite?"取消收藏":"收藏");
        if(personalDisliked!=null){personalDisliked.setText("不喜欢");MediaStyle.icon(personalDisliked,"ban",work.optInt("disliked")==1);personalDisliked.setSelected(work.optInt("disliked")==1);personalDisliked.setContentDescription(work.optInt("disliked")==1?"取消不喜欢":"不喜欢");PlayerChrome.quiet(personalDisliked,"ban",false);personalDisliked.setGravity(Gravity.START|Gravity.CENTER_VERTICAL);}
        stylePlayerPersonal();updatePortraitInfo();
    }
    private void togglePersonal(String field){
        if(!requireLibrary("我的评价"))return;
        if(work==null||file==null)return;
        try{savePersonal(work,new JSONObject().put(field,work.optInt(field)!=1));}catch(Exception e){error(e);}
    }
    private void savePersonal(JSONObject target,JSONObject fields){
        if(!requireLibrary("我的评价"))return;
        long id=target.optLong("id");if(personalPending.contains(id))return;
        personalPending.add(id);refreshPersonal();handler.removeCallbacks(hideControls);
        Api client=api;
        network.execute(()->{
            try{
                JSONObject response=client.post("/api/works/"+id+"/personal",fields);JSONObject saved=response.optJSONObject("personal");
                runOnUiThread(()->{
                    if(isDestroyed())return;
                    personalPending.remove(id);
                    try{
                        if(saved!=null){for(String key:new String[]{"rating","favorite","watchlist","liked","disliked"})target.put(key,saved.opt(key));}
                        else {java.util.Iterator<String> keys=fields.keys();while(keys.hasNext()){String key=keys.next();Object value=fields.get(key);target.put(key,value instanceof Boolean?((Boolean)value?1:0):value);}if(fields.optBoolean("liked")||fields.optBoolean("favorite"))target.put("disliked",0);if(fields.optBoolean("disliked"))target.put("liked",0);}
                        if(work!=null&&work.optLong("id")==id){for(String key:new String[]{"rating","favorite","watchlist","liked","disliked"})work.put(key,target.opt(key));refreshPersonal();}
                    }catch(Exception ignored){}
                    Toast.makeText(this,"已保存",Toast.LENGTH_SHORT).show();scheduleHide();
                });
            }catch(Exception exception){runOnUiThread(()->{if(isDestroyed())return;personalPending.remove(id);refreshPersonal();Toast.makeText(this,"未保存，请重试："+exception.getMessage(),Toast.LENGTH_LONG).show();scheduleHide();});}
        });
    }
    private void choosePersonalRating(){
        if(!requireLibrary("我的评分"))return;
        if(work==null||file==null)return;
        JSONObject target=work;String[] labels=new String[11];labels[0]="清除评分";for(int i=1;i<=10;i++)labels[i]=i+" 分";
        personalDialogOpen=true;handler.removeCallbacks(hideControls);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("我的评分 · "+work.optString("title")).setSingleChoiceItems(labels,work.isNull("rating")?0:work.optInt("rating"),(d,index)->{
            try{savePersonal(target,new JSONObject().put("rating",index==0?JSONObject.NULL:index));}catch(Exception e){error(e);}d.dismiss();
        }).setNegativeButton("取消",null).create();
        dialog.setOnDismissListener(d->{personalDialogOpen=false;scheduleHide();});dialog.show();MediaStyle.dialogActions(dialog);
    }

    private String settingSymbol(String name){
        switch(name){case "音轨":return "audio";case "字幕":return "subtitle";case "播放速度":return "speed";case "自动播放下一集":return "auto";case "选集 / 文件":return "files";case "时间点书签":return "bookmark";case "我的评价":case "评分":return "star";case "收藏":return "heart";case "不喜欢":return "ban";case "播放队列":return "files";case "VR 设置":return "eyes";case "上个视频":return "previous";case "下个视频":return "next";default:return "settings";}
    }
    private String settingSummary(String name){
        if(externalPlayback&&libraryAction(name))return "仅媒体库";
        switch(name){case "音轨":return "默认";case "字幕":return player!=null&&player.getSpuTrack()>=0?"已开启":"关闭";case "播放速度":return PlaybackPolicy.speedLabel(getSharedPreferences("player",0).getFloat("speed",1))+"×";case "自动播放下一集":return getSharedPreferences("player",0).getBoolean("auto_next",true)?"已开启":"关闭";case "实时美颜":return beauty.enabled&&!beautyUnavailable?"已开启":"关闭";case "选集 / 文件":return work!=null&&work.optJSONArray("files")!=null?work.optJSONArray("files").length()+" 个文件":"";case "评分":return work!=null&&!work.isNull("rating")?work.optInt("rating")+" 分":"未评分";case "收藏":return work!=null&&work.optInt("favorite")==1?"已收藏":"";case "不喜欢":return work!=null&&work.optInt("disliked")==1?"已标记":"";case "VR 设置":return panoramaWindow?"普通观看":vrCinema?"影院模式":vrEnabled?(vrHeadset?"双眼":"单眼"):"关闭";default:return "";}
    }
    private void addSettingGroup(LinearLayout page,LinearLayout card){LinearLayout.LayoutParams group=new LinearLayout.LayoutParams(-1,-2);if(page.getChildCount()>0)group.topMargin=dp(16);page.addView(card,group);}
    private AlertDialog playerOptions(String heading,String[] names,Runnable[] actions){
        cancelHoldSpeed();LinearLayout page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);page.setPadding(dp(16),dp(8),dp(16),dp(16));ScrollView scroll=new ScrollView(this);scroll.addView(page);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle(heading).setView(scroll).setNegativeButton("关闭",null).create();LinearLayout card=PlayerChrome.card(this);addSettingGroup(page,card);
        for(int index=0;index<names.length;index++){
            String name=names[index];Runnable action=actions[index];
            if(action==null){TextView caption=label(name,13);caption.setTextColor(PlayerChrome.muted());caption.setPadding(0,dp(16),0,dp(8));page.addView(caption);card=PlayerChrome.card(this);addSettingGroup(page,card);continue;}
            Button control=button(name,()->{dialog.dismiss();action.run();});PlayerChrome.row(card,control,settingSymbol(name),settingSummary(name),true);
            if(name.equals("实时美颜")){beautyControl=control;refreshBeauty();}
            if(heading.equals("我的评价")&&name.equals("不喜欢")){personalDisliked=control;refreshPersonal();}
        }
        playbackDialogs++;handler.removeCallbacks(hideControls);dialog.setOnDismissListener(d->{if(heading.equals("我的评价"))personalDisliked=null;playbackDialogs--;scheduleHide();});dialog.show();MediaStyle.sheet(dialog);
        if(root.getWidth()>root.getHeight()&&dialog.getWindow()!=null){dialog.getWindow().setGravity(Gravity.RIGHT);dialog.getWindow().setLayout(Math.min(dp(360),Math.max(dp(300),root.getWidth()/2)),-1);}return dialog;
    }
    private void showPersonalMenu(){
        if(personalFavorite.getParent()==landscapePersonal){
            playerOptions("我的评价",new String[]{"不喜欢"},new Runnable[]{()->togglePersonal("disliked")});
        }else{
            playerOptions("我的评价",new String[]{"评分","收藏","不喜欢"},
                new Runnable[]{this::choosePersonalRating,()->togglePersonal("favorite"),()->togglePersonal("disliked")});
        }
    }
    private void playbackSettings(){
        cancelHoldSpeed();LinearLayout content=new LinearLayout(this);content.setOrientation(LinearLayout.VERTICAL);content.setPadding(dp(16),dp(8),dp(16),dp(12));
        LinearLayout tabs=new LinearLayout(this);tabs.setTag("playerSettingTabs");content.addView(tabs);
        ScrollView scroll=new ScrollView(this);LinearLayout page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);page.setTag("playerSettingActions");scroll.addView(page);LinearLayout.LayoutParams optionsGroup=new LinearLayout.LayoutParams(-1,-2);optionsGroup.topMargin=dp(12);content.addView(scroll,optionsGroup);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("播放选项").setView(content).setNegativeButton("关闭",null).create();String[] titles={"常用","画面","高级"};
        for(int i=0;i<titles.length;i++){final int tab=i;Button choice=button(titles[i],()->{for(int j=0;j<tabs.getChildCount();j++)PlayerChrome.tabSelected((FrameLayout)tabs.getChildAt(j),j==tab);renderSettingsTab(page,dialog,tab);});tabs.addView(PlayerChrome.tab(choice,i==0),new LinearLayout.LayoutParams(0,-2,1));}
        renderSettingsTab(page,dialog,0);playbackDialogs++;handler.removeCallbacks(hideControls);dialog.setOnDismissListener(d->{playbackDialogs--;scheduleHide();});dialog.show();MediaStyle.sheet(dialog);
        if(dialog.getWindow()!=null){if(root.getWidth()>root.getHeight()){dialog.getWindow().setGravity(Gravity.RIGHT);dialog.getWindow().setLayout(Math.min(dp(380),root.getWidth()/2),-1);}else dialog.getWindow().setLayout(-1,Math.max(dp(320),Math.round(getResources().getDisplayMetrics().heightPixels*.72f)));}
    }
    private void renderSettingsTab(LinearLayout page,AlertDialog dialog,int tab){
        page.removeAllViews();String[] names;Runnable[] actions;
        if(externalPlayback&&tab==0){TextView scope=label("外部视频独立播放；评分、书签、选集和队列等操作仅适用于媒体库影片。",NativeActionTokens.bodyMediumSp());scope.setTextColor(PlayerChrome.muted());scope.setPadding(0,0,0,dp(8));page.addView(scope);}
        if(tab==1){names=new String[]{"屏幕方向","画中画","VR 设置","实时美颜","切换全屏"};actions=new Runnable[]{this::orientationSettings,this::openPictureInPicture,this::vrSettings,this::beautySettings,()->setPlayerImmersive(!immersive)};}
        else if(tab==2){names=new String[]{"解码模式","播放诊断","蓝牙 / 手柄映射",getString(R.string.player_shortcuts),"接力到电脑"};actions=new Runnable[]{this::decoder,this::diagnostics,()->{if(controller!=null)controller.settings();},this::showKeyboardShortcuts,this::handoffToPc};}
        else {names=new String[]{"音轨","字幕","播放速度","自动播放下一集","选集 / 文件","时间点书签","我的评价","播放队列","上个视频","下个视频"};actions=new Runnable[]{()->tracks(false),this::subtitleOptions,this::speedSettings,this::autoNextSettings,this::chooseFile,this::bookmarkMenu,this::showPersonalMenu,this::showPlayerQueue,()->stepVideo(-1),()->stepVideo(1)};}
        LinearLayout card=PlayerChrome.card(this);addSettingGroup(page,card);
        for(int i=0;i<names.length;i++){
            if(names[i].equals("自动播放下一集")){
                final com.google.android.material.materialswitch.MaterialSwitch[] toggle={null};Button choice=button(names[i],()->toggle[0].setChecked(!toggle[0].isChecked()));
                toggle[0]=PlayerChrome.toggleRow(card,choice,getSharedPreferences("player",0).getBoolean("auto_next",true),enabled->getSharedPreferences("player",0).edit().putBoolean("auto_next",enabled).apply());if(externalPlayback){choice.setEnabled(false);toggle[0].setEnabled(false);choice.setContentDescription("自动播放下一集，仅媒体库可用");toggle[0].setContentDescription("自动播放下一集，仅媒体库可用");}continue;
            }
            if(tab==0&&(i==4||i==8)){card=PlayerChrome.card(this);addSettingGroup(page,card);}Runnable action=actions[i];Button choice=button(names[i],()->{dialog.dismiss();action.run();});
            if(names[i].equals("上个视频")||names[i].equals("下个视频"))choice.setEnabled(!navigationPending&&work!=null&&file!=null);
            if(externalPlayback&&libraryAction(names[i])){choice.setEnabled(false);choice.setContentDescription(names[i]+"，仅媒体库可用");}
            PlayerChrome.row(card,choice,settingSymbol(names[i]),settingSummary(names[i]),true);if(names[i].equals("实时美颜")){beautyControl=choice;refreshBeauty();}
        }
    }
    private void showKeyboardShortcuts(){
        showDialog(new AlertDialog.Builder(this).setTitle(R.string.player_shortcuts)
            .setMessage(R.string.player_shortcut_list).setPositiveButton(android.R.string.ok,null));
    }
    private void showPlayerQueue(){
        if(!requireLibrary("手机播放队列"))return;
        JSONArray ids;try{ids=new JSONArray(getSharedPreferences("queue",0).getString("ids","[]"));}catch(Exception ignored){ids=new JSONArray();}
        if(ids.length()==0){showDialog(new AlertDialog.Builder(this).setTitle("手机播放队列").setMessage("当前没有手机队列，可从媒体库列表操作中生成随机队列。").setPositiveButton("关闭",null));return;}
        final JSONArray queue=ids;StringBuilder query=new StringBuilder();for(int i=0;i<ids.length();i++){if(i>0)query.append(',');query.append(ids.optLong(i));}
        final int ticket=generation;network.execute(()->{try{JSONObject titles=api.get("/api/queue-titles?ids="+query).getJSONObject("titles");runOnUiThread(()->{if(isDestroyed()||ticket!=generation)return;String[] labels=new String[queue.length()];for(int i=0;i<labels.length;i++)labels[i]=titles.optString(String.valueOf(queue.optLong(i)),"影片已离线");AlertDialog dialog=new AlertDialog.Builder(this).setTitle("手机播放队列").setItems(labels,(d,index)->{queueMode=true;getSharedPreferences("queue",0).edit().putInt("index",index).apply();load(queue.optLong(index),0);}).setNegativeButton("关闭",null).create();dialog.show();MediaStyle.sheet(dialog);});}catch(Exception error){runOnUiThread(()->{if(!isDestroyed())featureError(error);});}});
    }
    private void pictureSettings(){
        playerOptions("画面设置",new String[]{"屏幕方向","画中画","VR 设置","实时美颜","切换全屏"},new Runnable[]{this::orientationSettings,this::openPictureInPicture,this::vrSettings,this::beautySettings,()->setPlayerImmersive(!immersive)});
    }
    private void subtitleOptions(){
        playerOptions("字幕",new String[]{"选择字幕轨道","字幕同步与样式"},new Runnable[]{()->tracks(true),this::subtitleSettings});
    }
    private void speedSettings(){
        cancelHoldSpeed();
        showDialog(new AlertDialog.Builder(this).setTitle("播放速度").setSingleChoiceItems(new String[]{"0.5×","0.75×","1×","1.25×","1.5×","1.75×","2×"},
            java.util.Arrays.binarySearch(new float[]{.5f,.75f,1f,1.25f,1.5f,1.75f,2f},getSharedPreferences("player",0).getFloat("speed",1)),(d,n)->{
                float rate=new float[]{.5f,.75f,1f,1.25f,1.5f,1.75f,2f}[n];getSharedPreferences("player",0).edit().putFloat("speed",rate).apply();if(player!=null&&player.getRate()!=rate)player.setRate(rate);refreshQuickSpeed();d.dismiss();
            }).setNegativeButton("取消",null));
    }
    private void autoNextSettings(){
        showDialog(new AlertDialog.Builder(this).setTitle("自动播放下一集").setSingleChoiceItems(new String[]{"开启","关闭"},getSharedPreferences("player",0).getBoolean("auto_next",true)?0:1,(d,n)->{getSharedPreferences("player",0).edit().putBoolean("auto_next",n==0).apply();d.dismiss();}).setNegativeButton("取消",null));
    }
    private void orientationSettings(){
        showDialog(new AlertDialog.Builder(this).setTitle("屏幕方向").setSingleChoiceItems(new String[]{"自动：按视频显示比例","横屏","竖屏"},orientationMode,(d,index)->{
            orientationMode=index;getSharedPreferences("playback",0).edit().putInt("orientation",index).apply();applyOrientation();d.dismiss();
        }).setNegativeButton("取消",null));
    }
    private void updateVideoGeometry(){
        if(player==null)return;
        org.videolan.libvlc.interfaces.IMedia.VideoTrack track=player.getCurrentVideoTrack();
        if(track==null)return;
        double aspect=track.height>0?(double)track.width/track.height:16.0/9;
        if(track.sarDen>0&&track.sarNum>0)aspect*=((double)track.sarNum/track.sarDen);
        if(track.orientation>=org.videolan.libvlc.interfaces.IMedia.VideoTrack.Orientation.LeftTop)aspect=1/aspect;
        vrVideo.setDisplayAspect((float)aspect);
        double previous=pictureAspect;
        pictureAspect=Double.isFinite(aspect)&&aspect>0?aspect:16.0/9;
        if(pictureInPicture&&Math.abs(pictureAspect-previous)>.01){
            try{setPictureInPictureParams(pictureParams());}catch(IllegalStateException ignored){}
        }
        videoOrientation=PlaybackPolicy.orientation(track.width,track.height,track.sarNum,track.sarDen,
            track.orientation>=org.videolan.libvlc.interfaces.IMedia.VideoTrack.Orientation.LeftTop);
        applyOrientation();
    }
    private void applyOrientation(){
        if(smallWindow())return;
        int mode=orientationMode==0?videoOrientation:orientationMode;
        int orientation=vrEnabled||mode==PlaybackPolicy.LANDSCAPE?ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE:
            mode==PlaybackPolicy.PORTRAIT?ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT:ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED;
        if(orientation!=lastRequestedOrientation){lastRequestedOrientation=orientation;setRequestedOrientation(orientation);}
    }
    private boolean smallWindow(){return pictureInPicture||pictureInPictureRequested;}

    private PictureInPictureParams pictureParams(){
        int aspect=(int)Math.round(1000*Math.max(.42,Math.min(2.38,pictureAspect)));
        return new PictureInPictureParams.Builder().setAspectRatio(new android.util.Rational(aspect,1000)).build();
    }

    private void openPictureInPicture(){
        if(smallWindow())return;
        if(!getPackageManager().hasSystemFeature(PackageManager.FEATURE_PICTURE_IN_PICTURE)){
            Toast.makeText(this,"此设备不支持画中画",Toast.LENGTH_SHORT).show();return;
        }
        if(vrEnabled||!ready||player==null){
            Toast.makeText(this,"请先播放普通视频再打开画中画",Toast.LENGTH_SHORT).show();return;
        }
        cancelHoldSpeed();
        pictureInPictureRequested=true;
        setPictureLayout(true);
        try{if(enterPictureInPictureMode(pictureParams()))return;}
        catch(IllegalStateException|IllegalArgumentException|SecurityException ignored){}
        pictureInPictureRequested=false;
        setPictureLayout(false);
        Toast.makeText(this,"无法打开画中画，请检查系统画中画权限",Toast.LENGTH_SHORT).show();
    }

    private void setPictureLayout(boolean small){
        if(root==null)return;
        overlay.setVisibility(small?View.GONE:View.VISIBLE);
        controlWidth=-1;root.requestLayout();
        showControls(!small);
        if(!small){setPlayerImmersive(immersive);applyOrientation();}
    }

    @Override public void onPictureInPictureModeChanged(boolean active,Configuration configuration){
        super.onPictureInPictureModeChanged(active,configuration);
        if(active)cancelHoldSpeed();
        pictureInPicture=active;pictureInPictureRequested=false;
        setPictureLayout(active);
        if(controller!=null&&active)controller.active(true);
    }
    private boolean transferring;
    private void handoffToPc(){
        if(!requireLibrary("接力到电脑")||transferring||file==null||work==null||!ready)return;
        long id=file.optLong("id"),workId=work.optLong("id"),moment=positionMs();
        int ticket=generation;
        transferring=true;
        Toast.makeText(this,"正在等待电脑确认…",Toast.LENGTH_SHORT).show();
        network.execute(()->{
            try{
                PlaybackHandoff.request(api,new JSONObject().put("action","open").put("work_id",workId)
                    .put("file_id",id).put("position",moment/1000.0),id);
                runOnUiThread(()->{
                    if(isDestroyed()||generation!=ticket||file==null||file.optLong("id")!=id)return;
                    if(player!=null&&player.isPlaying())performAction(ControllerBindings.Action.PAUSE);
                    Toast.makeText(this,"电脑已接收影片",Toast.LENGTH_SHORT).show();
                });
            }catch(Exception error){featureError(error);}
            finally{runOnUiThread(()->transferring=false);}
        });
    }
    private void seekTo(long position){
        cancelHoldSpeed();
        if(player==null||!player.isSeekable())return;
        long origin=positionMs();seekGuard=2;lastPosition=PlaybackPolicy.seek(position,durationMs(),0);measurements.seek(lastPosition,origin,android.os.SystemClock.elapsedRealtime());player.setTime(lastPosition);tick(false,false);updateProgress();
    }
    private void saveFov(float value){getSharedPreferences("playback",0).edit().putInt("vr_fov",Math.round(value)).apply();saveVrPreferences();}
    private boolean quickOpen,quickMarks;
    private int quickIndex;
    private long quickLast,quickNext,quickOpened;
    private float quickYaw,quickPitch;
    private static final ControllerBindings.Action[] QUICK={
        ControllerBindings.Action.VR_TIMELINE,ControllerBindings.Action.FORWARD,
        ControllerBindings.Action.NEXT_EPISODE,ControllerBindings.Action.VR_MARK,
        ControllerBindings.Action.VR_BOOKMARKS,ControllerBindings.Action.RECENTER,
        ControllerBindings.Action.ZOOM_IN,ControllerBindings.Action.ZOOM_OUT,
        ControllerBindings.Action.VR_SPEED,ControllerBindings.Action.NONE,ControllerBindings.Action.PREVIOUS_EPISODE,
        ControllerBindings.Action.BACKWARD,ControllerBindings.Action.TOGGLE
    };
    private final Runnable quickTick=this::updateQuick;
    private void stopQuick(){
        handler.removeCallbacks(quickTick);
        if(!quickOpen)return;
        quickOpen=false;
        if(quickMarks)closeVrMarks();
        quickMarks=false;vrVideo.bookmarkPanel(null);
    }
    private void openQuick(){
        if(!vrInputAvailable()||!ready)return;
        closeVrMarks();showControls(false);vrVideo.bookmarkPanel(null);
        quickOpen=true;quickMarks=false;quickIndex=0;
        quickYaw=vrVideo.headYaw();quickPitch=vrVideo.headPitch();
        quickOpened=quickLast=android.os.SystemClock.uptimeMillis();quickNext=quickLast+1700;
        drawQuick();handler.postDelayed(quickTick,60);
    }
    private void drawQuick(){
        String label;
        if(quickMarks){
            if(vrMarks==null||!vrMarks.ready)return;
            drawVrMarks();
            return;
        }else{
            ControllerBindings.Action selected=QUICK[quickIndex];
            label=(quickIndex+1)+"/"+QUICK.length+"   "+(selected==ControllerBindings.Action.NONE?"关闭":selected==ControllerBindings.Action.VR_TIMELINE?"选择进度":selected.label);
            if(selected==ControllerBindings.Action.VR_SPEED&&player!=null)label+="  "+player.getRate()+"×";
        }
        String hint=vrTracking&&vrVideo.hasTracking()?"左右转头切换":"自动轮选";
        vrVideo.quickPanel("‹   "+label+"   ›\n"+hint+"   ·   主键确认   ·   长按退出",quickYaw,quickPitch);
    }
    private void moveQuick(int delta){
        if(quickMarks){
            if(vrMarks==null||!vrMarks.ready)return;
            vrMarks.move(delta);
        }else{
            do{quickIndex=Math.floorMod(quickIndex+delta,QUICK.length);}
            while(externalPlayback&&(QUICK[quickIndex]==ControllerBindings.Action.VR_MARK||
                  QUICK[quickIndex]==ControllerBindings.Action.VR_BOOKMARKS));
        }
        quickLast=android.os.SystemClock.uptimeMillis();
        drawQuick();
    }
    private void updateQuick(){
        if(!quickOpen)return;
        long now=android.os.SystemClock.uptimeMillis();
        if(!vrInputAvailable()||controlsVisible||now-quickLast>=8000||quickMarks&&vrMarks==null){stopQuick();return;}
        if(quickMarks&&vrMarks.manual){handler.postDelayed(quickTick,60);return;}
        float delta=VrProjection.wrap(vrVideo.headYaw()-quickYaw);
        if(!vrTracking||!vrVideo.hasTracking()){
            if(now-quickOpened>1700L*(quickMarks&&vrMarks!=null?vrMarks.items.size()+2:QUICK.length+1)){stopQuick();return;}
            if(now>=quickNext){moveQuick(1);quickNext=now+1700;}
        }else if(Math.abs(delta)<5)quickNext=now;
        else if(Math.abs(delta)>10&&now>=quickNext){
            moveQuick(delta>0?1:-1);quickNext=now+850;
        }
        handler.postDelayed(quickTick,60);
    }
    private void compactAction(CompactRemote.Input input){
        if(!vrInputAvailable())return;
        boolean secondary=input==CompactRemote.Input.SECONDARY;
        if(quickOpen){
            if(input!=CompactRemote.Input.PRIMARY){stopQuick();return;}
            if(quickMarks){
                if(vrMarks==null||!vrMarks.ready)return;
                if(turnBookmarkPage())return;
                long target=vrMarks.index==0?-1:vrMarks.position();
                stopQuick();
                if(target<0)openVrMarks(true);else seekTo(target);
                return;
            }
            ControllerBindings.Action selected=QUICK[quickIndex];
            if(selected==ControllerBindings.Action.VR_BOOKMARKS){
                quickMarks=true;quickOpened=quickLast=android.os.SystemClock.uptimeMillis();openVrMarks(false);return;
            }
            stopQuick();
            if(selected!=ControllerBindings.Action.NONE)performAction(selected);
            return;
        }
        if(vrMarks!=null){
            if(input==CompactRemote.Input.PRIMARY)performAction(ControllerBindings.Action.TOGGLE);
            else closeVrMarks();
            return;
        }
        if(vrVideo.timelineVisible()){vrVideo.toggleTimeline();return;}
        if(input==CompactRemote.Input.LONG)performAction(ControllerBindings.Action.RECENTER);
        else if(input==CompactRemote.Input.MARK)openVrMarks(true);
        else if(secondary||input==CompactRemote.Input.OPEN||
                (input==CompactRemote.Input.PRIMARY&&getSharedPreferences("vr_remote",0).getInt("mode",0)==1))openQuick();
        else performAction(ControllerBindings.Action.TOGGLE);
    }
    private VrBookmarks vrMarks;
    private void closeVrMarks(){
        if(vrMarks!=null){vrMarks=null;vrVideo.bookmarkPanel(null);}
    }
    private void openVrMarks(boolean save){
        if(!vrInputAvailable()||!ready||file==null||externalPlayback||player==null||!player.isSeekable())return;
        cancelHoldSpeed();
        showControls(false);
        VrBookmarks menu=vrMarks=new VrBookmarks();
        if(controller!=null)handler.post(()->{if(vrMarks==menu&&controller!=null)controller.clearHeld();});
        long id=file.optLong("id"),moment=positionMs();
        vrVideo.bookmarkPanel(save?"正在保存 "+clock(moment):"正在读取书签…");
        network.execute(()->{
            try{
                String path="/api/files/"+id+"/bookmarks";
                if(save){
                    api.post(path,new JSONObject().put("position",moment/1000.0).put("title","VR "+clock(moment)).put("note",""));
                    runOnUiThread(()->{if(vrMarks==menu&&!isDestroyed())markNotice(menu,"已保存  "+clock(moment));});
                    return;
                }
                JSONArray items=api.get(path).getJSONArray("items");
                runOnUiThread(()->{
                    if(vrMarks!=menu||isDestroyed())return;
                    menu.load(items);drawVrMarks();
                });
            }catch(Exception error){
                String message=save?"保存失败，请检查连接":"读取失败，请检查连接";
                runOnUiThread(()->{if(vrMarks==menu&&!isDestroyed())markNotice(menu,message);});
            }
        });
    }
    private void markNotice(VrBookmarks menu,String text){
        vrVideo.bookmarkPanel(text);
        handler.postDelayed(()->{if(vrMarks==menu)closeVrMarks();},1500);
    }
    private void drawVrMarks(){
        if(quickMarks)quickLast=android.os.SystemClock.uptimeMillis();
        vrVideo.bookmarkWheel(vrMarks.wheel());
    }
    private boolean turnBookmarkPage(){
        if(!vrMarks.turnPage())return false;
        drawVrMarks();
        return true;
    }
    private void performAction(ControllerBindings.Action action){
        if(action==ControllerBindings.Action.VR_SPEED&&vrEnabled&&player!=null){
            float rate=player.getRate(),next=1;
            for(float candidate:new float[]{.75f,1,1.25f,1.5f,2}){
                if(candidate>rate+.01f){next=candidate;break;}
                if(candidate==2)next=.75f;
            }
            player.setRate(next);
            getSharedPreferences("player",0).edit().putFloat("speed",next).apply();
            refreshQuickSpeed();
            if(!quickOpen)openQuick();
            quickIndex=java.util.Arrays.asList(QUICK).indexOf(action);
            quickLast=android.os.SystemClock.uptimeMillis();
            if(quickOpen)drawQuick();
            return;
        }
        if(action==ControllerBindings.Action.VR_PANEL){compactAction(CompactRemote.Input.OPEN);return;}
        if(quickOpen){
            switch(action){
                case PAN_RIGHT:case FORWARD:case ZOOM_OUT:moveQuick(1);break;
                case PAN_LEFT:case BACKWARD:case ZOOM_IN:moveQuick(-1);break;
                case TOGGLE:compactAction(CompactRemote.Input.PRIMARY);break;
                default:stopQuick();break;
            }
            return;
        }
        if(vrMarks!=null){
            if(action==ControllerBindings.Action.VR_TIMELINE||action==ControllerBindings.Action.VR_BOOKMARKS||action==ControllerBindings.Action.CONTROLS){closeVrMarks();return;}
            if(!vrMarks.ready)return;
            switch(action){
                case FORWARD:case ZOOM_OUT:vrMarks.move(1);drawVrMarks();break;
                case BACKWARD:case ZOOM_IN:vrMarks.move(-1);drawVrMarks();break;
                case TOGGLE:
                    if(turnBookmarkPage())return;
                    if(vrMarks.index==0)openVrMarks(true);
                    else{long target=vrMarks.position();closeVrMarks();seekTo(target);}
                    break;
                default:break;
            }
            return;
        }
        if(action==ControllerBindings.Action.VR_MARK||action==ControllerBindings.Action.VR_BOOKMARKS||
            (action==ControllerBindings.Action.ZOOM_OUT&&vrEnabled&&vrVideo.timelineVisible()&&!externalPlayback)){
            openVrMarks(action==ControllerBindings.Action.VR_MARK);return;
        }
        if(action.pans()){
            if(vrEnabled){
                vrVideo.panBy(action.yawStep,action.pitchStep);
                if(file!=null){remoteViewPending=true;handler.removeCallbacks(persistRemoteView);handler.postDelayed(persistRemoteView,240);}
            }
            return;
        }
        if(action==ControllerBindings.Action.VR_TIMELINE){
            if(!vrInputAvailable()||!ready||player==null||!player.isSeekable())return;
            long duration=durationMs();
            if(duration<=0)return;
            vrVideo.setGazePlayback(positionMs(),duration);
            if(controlsVisible)showControls(false);
            else refreshGaze();
            vrVideo.toggleTimeline();
            return;
        }
        cancelHoldSpeed();
        switch(action){
            case TOGGLE:if(externalPlayback&&player==null){startPlayback();break;}if(player!=null){if(player.isPlaying())player.pause();else if(focus())player.play();tick(false,false);updateProgress();}break;
            case PLAY:if(externalPlayback&&player==null){startPlayback();break;}if(player!=null&&focus())player.play();break;
            case PAUSE:if(player!=null){player.pause();tick(false,false);updateProgress();}break;
            case FORWARD:if(player!=null)seekTo(PlaybackPolicy.seek(positionMs(),durationMs(),10000));break;
            case BACKWARD:if(player!=null)seekTo(PlaybackPolicy.seek(positionMs(),durationMs(),-10000));break;
            case NEXT_EPISODE:stepVideo(1);break;
            case PREVIOUS_EPISODE:stepVideo(-1);break;
            case PROJECTION:if(vrEnabled&&!vrCinema){vrFish=!vrFish;vrVideo.configure(vrFish,vrHeadset,vrSwap,vrTracking);refreshVrToolbar();
                getSharedPreferences("playback",0).edit().putBoolean("vr_fish",vrFish).apply();saveVrPreferences();Toast.makeText(this,vrFish?"鱼眼模式":"标准模式",Toast.LENGTH_SHORT).show();}break;
            case ZOOM_IN:case ZOOM_OUT:if(vrEnabled){vrVideo.setFov(vrVideo.getFov()+(action==ControllerBindings.Action.ZOOM_IN?-5:5));saveFov(vrVideo.getFov());}break;
            case RECENTER:if(vrEnabled){vrVideo.recenter();saveVrPreferences();}break;
            case RESET_VIEW:if(vrEnabled){vrVideo.recenter();vrVideo.setFov(90);saveFov(90);}break;
            case CONTROLS:showControls(!controlsVisible);return;
            case NONE:return;
        }
        if(!vrEnabled||!vrHeadset)showControls(true);
    }
    @Override public boolean dispatchKeyEvent(KeyEvent event){
        if(vrMarks!=null){
            int code=event.getKeyCode();
            boolean confirm=code==KeyEvent.KEYCODE_BUTTON_A||code==KeyEvent.KEYCODE_DPAD_CENTER||code==KeyEvent.KEYCODE_ENTER;
            if(confirm||code==KeyEvent.KEYCODE_BUTTON_B){
                if(event.getAction()==KeyEvent.ACTION_UP&&!event.isCanceled()){
                    if(confirm&&vrMarks.ready)performAction(ControllerBindings.Action.TOGGLE);
                    else if(!confirm){if(quickOpen)stopQuick();else closeVrMarks();}
                }
                return true;
            }
        }
        if(quickOpen&&event.getKeyCode()==KeyEvent.KEYCODE_BACK){
            if(event.getAction()==KeyEvent.ACTION_UP)stopQuick();
            return true;
        }
        if(vrMarks!=null&&event.getKeyCode()==KeyEvent.KEYCODE_BACK){
            if(event.getAction()==KeyEvent.ACTION_UP)closeVrMarks();
            return true;
        }
        boolean handled=controller!=null?controller.key(event,key->root!=null&&keyboardShortcut(key))
            :root!=null&&keyboardShortcut(event);
        return handled||super.dispatchKeyEvent(event);
    }
    private boolean wheelStickHeld;
    @Override public boolean dispatchGenericMotionEvent(MotionEvent event){
        if((vrMarks!=null||wheelStickHeld)&&event.getActionMasked()==MotionEvent.ACTION_MOVE&&
                (event.isFromSource(android.view.InputDevice.SOURCE_JOYSTICK)||
                 event.isFromSource(android.view.InputDevice.SOURCE_GAMEPAD)||
                 event.isFromSource(android.view.InputDevice.SOURCE_DPAD))){
            int sector=BookmarkWheel.direction(event,vrMarks==null?1:vrMarks.sectors());
            wheelStickHeld=sector>=0;
            if(vrMarks!=null&&vrMarks.ready&&vrMarks.select(sector))drawVrMarks();
            return true;
        }
        int action=event.getActionMasked();
        if(root!=null&&event.isFromSource(android.view.InputDevice.SOURCE_MOUSE)
                &&(action==MotionEvent.ACTION_HOVER_MOVE||action==MotionEvent.ACTION_HOVER_ENTER))
            showControls(true,true);
        return controller!=null&&controller.motion(event)||super.dispatchGenericMotionEvent(event);
    }
    @Override public void onConfigurationChanged(Configuration configuration){
        super.onConfigurationChanged(configuration);if(root!=null){root.requestApplyInsets();handler.post(refreshSurfaces);}
    }
    @Override public void onWindowFocusChanged(boolean focused){super.onWindowFocusChanged(focused);if(focused&&root!=null&&!smallWindow())setPlayerImmersive(immersive);if(!focused){cancelHoldSpeed();if(controller!=null)controller.clearHeld();}refreshGaze();}
    private void setPlaybackNotice(String text,Notice notice){
        if(status==null)return;
        // An asynchronous record/session success must not erase a visible decoding error.
        if(notice==Notice.NONE&&(playbackNotice==Notice.ERROR||playbackNotice==Notice.WARNING))return;
        if(notice==Notice.NONE&&playbackNotice==Notice.NONE&&TextUtils.equals(status.getText(),text))return;
        playbackNotice=notice;refreshBufferingIndicator();status.setText(text);status.setTextColor(notice==Notice.ERROR?NativeActionTokens.error(true):PlayerChrome.text());status.setContentDescription("播放状态："+text+"。点击查看完整信息");status.setVisibility(notice==Notice.NONE?View.GONE:View.VISIBLE);
        controlWidth=-1;if(root!=null)root.requestLayout();if(notice!=Notice.NONE)showControls(true);
    }
    private void showFinalPlaybackError(){
        cancelHoldSpeed();if(gestureHint!=null)gestureHint.setVisibility(View.GONE);
        setPlaybackNotice("播放失败，请检查网络或文件是否损坏。可切换音轨、字幕或解码模式后重试。",Notice.ERROR);
    }
    private void error(Exception exception) {
        runOnUiThread(()->{if(!isDestroyed()){setPlaybackNotice("无法播放："+exception.getMessage(),Notice.ERROR);showDialog(new AlertDialog.Builder(this).setTitle("播放失败").setMessage(exception.getMessage()).setPositiveButton("返回",(d,w)->finish()).setNegativeButton("关闭",null));}});
    }
    private void load(long workId,long fileId) {
        if(!requireLibrary("媒体库载入"))return;
        if(filePicker!=null)filePicker.dismiss();
        cancelFileLoad();
        flushPreferences();
        // Finish the old decoder/session while file still identifies the old
        // episode. A surviving MediaPlayer prevents startPlayback from switching.
        stopPlayback(false);
        pauseAfterStyleChange=false;
        inputOverride=null;
        desiredWork=workId;desiredFile=fileId;videoOrientation=PlaybackPolicy.UNKNOWN;file=null;refreshPersonal();decoderMode=PlaybackDecoderPolicy.load(getSharedPreferences("playback",0));software=decoderMode==PlaybackDecoderPolicy.SOFTWARE;
        final int ticket=++generation;final Api.Cancellation current=new Api.Cancellation();loadCancellation=current;setNavigationPending(true);
        setPlaybackNotice(getString(R.string.episode_loading),Notice.LOADING);showControls(true);
        network.execute(()->{
            try {
                long scope=queueMode?getSharedPreferences("queue",0).getLong("media_library_id",getIntent().getLongExtra("media_library_id",0)):getIntent().getLongExtra("media_library_id",0);
                JSONObject data=api.get("/api/works/"+workId+LibraryScope.query(scope,"?"),current);long selected=fileId>0?fileId:data.optLong("resume_file_id");
                JSONArray files=data.getJSONArray("files");if(fileId<0&&files.length()>0)selected=files.getJSONObject(files.length()-1).getLong("id");JSONObject chosen=null;
                for(int i=0;i<files.length();i++)if(files.getJSONObject(i).getLong("id")==selected)chosen=files.getJSONObject(i);
                if(chosen==null&&fileId==0&&files.length()>0){chosen=files.getJSONObject(0);selected=chosen.getLong("id");}
                if(chosen==null)throw new Exception("媒体没有可播放的视频");
                JSONObject selectedFile=chosen;JSONArray captions=api.get("/api/files/"+selected+"/subtitles",current).getJSONArray("items");
                JSONObject savedPreferences=readPreferences(selected,current);
                runOnUiThread(()->{
                    if(isDestroyed()||ticket!=generation||current.cancelled())return;loadCancellation=null;
                    boolean sameWork=work!=null&&work.optLong("id")==data.optLong("id");setNavigationPending(false);work=data;
                    boolean nativeVr=VrProjection.autoEnable(data.optString("kind"));
                    if(!sameWork&&(!vrCinema||nativeVr))setVrEnabled(nativeVr);
                    vrVideo.recenter();file=selectedFile;refreshPersonal();filePreferences=savedPreferences;applyFilePreferences();applyOrientation();showControls(true);subtitles=captions;resumeMs=file.optInt("completed")==1?0:(long)(file.optDouble("position")*1000);
                    if(getIntent().hasExtra("start_position")){resumeMs=Math.max(0,Math.min((long)(getIntent().getDoubleExtra("start_position",0)*1000),durationFromFile()));getIntent().removeExtra("start_position");}
                    title.setText(work.optString("title")+(file.has("mobile_stream")?" · 4K 副本":"")+(work.optString("kind").equals("series")?" · S"+file.optInt("season")+" E"+file.optInt("episode"):work.optString("kind").equals("fans")&&!file.optString("name").isEmpty()?" · "+file.optString("name"):""));
                    if(started)startPlayback();
                });
            }catch(Exception exception){runOnUiThread(()->{if(!isDestroyed()&&ticket==generation&&!current.cancelled()){
                loadCancellation=null;setNavigationPending(false);setPlaybackNotice(getString(R.string.episode_load_failed),Notice.ERROR);showControls(true);
                if(started)showDialog(new AlertDialog.Builder(this).setTitle(R.string.episode_load_failed).setMessage(exception.getMessage()).setPositiveButton(R.string.episode_retry,(dialog,which)->load(workId,fileId)).setNegativeButton(R.string.episode_return,(dialog,which)->finish()));
            }});}
        });
    }
    private void cancelFileLoad(){Api.Cancellation pending=loadCancellation;loadCancellation=null;if(pending!=null)pending.cancel();}
    private PlaybackInput selectPlaybackInput(){
        if(inputOverride!=null)return inputOverride;
        PlaybackInput source=externalPlayback
            ?PlaybackInput.forSource(externalSource.title(),externalSource.mimeType(),!externalSource.isNetwork())
            :PlaybackInput.forSource(file.optString("filename",file.optString("name")),"",true);
        return source.withPatchedClock(BuildConfig.PATCHED_LIBVLC);
    }
    private void retryInput(MediaPlayer current,PlaybackInput next){
        inputOverride=next;
        handler.post(()->{
            if(player!=current||!started)return;
            restartDecoder(software);
            setPlaybackNotice("正在使用兼容读取方式重试…",Notice.LOADING);
        });
    }
    private boolean hasEmbeddedSubtitle(MediaPlayer current,MediaPlayer.Event event){
        // Check live ES choices before adding our own subtitle files. Media.getTrack() caches a
        // potentially partial list and avformat can advertise MP4 timed text without decoding it.
        if(event.type==MediaPlayer.Event.ESAdded)
            return event.getEsChangedType()==Media.Track.Type.Text&&event.getEsChangedID()>=0;
        if(event.type!=MediaPlayer.Event.Playing)return false;
        MediaPlayer.TrackDescription[] tracks=current.getSpuTracks();
        if(tracks!=null)for(MediaPlayer.TrackDescription track:tracks)if(track.id>=0)return true;
        return false;
    }
    private void startPlayback() {
        if(player!=null||(!externalPlayback&&file==null)||(externalPlayback&&externalSource==null)||!started||(usesGlVideo()&&vrVideo.videoTexture()==null))return;
        ending=false;sequence=0;seekGuard=2;session=null;progressRecovery=null;
        refreshGaze();
        ready=false;buffering=true;lastPosition=resumeMs;setPlaybackNotice("正在连接视频…",Notice.LOADING);measurements=new PlaybackMeasurements();measurements.buffering(true,android.os.SystemClock.elapsedRealtime());
        try {
            if(!externalPlayback)bridge=new PlaybackBridge(api.connection.base,api.connection.token,file.optLong("id"));
            playbackInput=selectPlaybackInput();
            ArrayList<String> options=playbackInput.vlcOptions();
            options.addAll(SubtitleAppearance.options(dp(filePreferences.optInt("subtitle_size",22)),
                (root.getHeight()>0?root.getHeight():getResources().getDisplayMetrics().heightPixels)*(100-filePreferences.optInt("subtitle_position",90))/100));
            vlc=new LibVLC(this,options);player=new MediaPlayer(vlc);
            player.setAudioOutputDevice("stereo");
            if(usesGlVideo()){
                playerGlRendering=true;
                player.getVLCVout().setVideoSurface(vrVideo.videoTexture());
                player.getVLCVout().setWindowSize(1920,1080);
                player.getVLCVout().attachViews();
            }else {playerGlRendering=false;player.attachViews(video,null,true,false);player.setVideoScale(MediaPlayer.ScaleType.SURFACE_BEST_FIT);}
            if(externalPlayback){openExternalMedia(player,vlc);return;}
            finishStartPlayback(new Media(vlc,Uri.parse(bridge.url(file.optString("mobile_stream",file.optString("stream"))))),false);
        }catch(Exception exception){stopPlayback(false);error(exception);}
    }
    private void openExternalMedia(MediaPlayer decoder,LibVLC decoderVlc){
        final int ticket=generation;final ExternalVideoSource source=externalSource;
        if(!decoderVlc.retain())throw new IllegalStateException("播放器已关闭");
        try{network.execute(()->{
            if(ticket!=generation||isDestroyed()){decoderVlc.release();return;}
            try{ExternalVideoSource.OpenedMedia opened=source.openMedia(decoderVlc);runOnUiThread(()->{
                try{if(isDestroyed()||ticket!=generation||player!=decoder||!started){opened.close();return;}externalMedia=opened;finishStartPlayback(opened.media,true);}
                finally{decoderVlc.release();}
            });}catch(Exception failure){runOnUiThread(()->{try{if(!isDestroyed()&&ticket==generation&&player==decoder){stopPlayback(false);error(failure);}}finally{decoderVlc.release();}});}
        });}catch(RuntimeException failure){decoderVlc.release();throw failure;}
    }
    private void finishStartPlayback(Media media,boolean sourceOwnsMedia){
        try{
            playbackInput.configureMedia(media);
            if(software)media.setHWDecoderEnabled(false,false);
            else if(decoderMode==PlaybackDecoderPolicy.MEDIACODEC_JNI){
                // Alternate Android MediaCodec API; retain software fallback for unsupported streams.
                media.addOption(":codec=mediacodec_jni,all");
            }else media.setHWDecoderEnabled(true,false);
            media.addOption(":start-time="+(resumeMs/1000.0));
            player.setMedia(media);if(!sourceOwnsMedia)media.release();
            final MediaPlayer current=player;
            // Set the initial rate before VLC starts its audio clock. Playing also fires on resume.
            float initialRate=getSharedPreferences("player",0).getFloat("speed",1f);
            if(current.getRate()!=initialRate)current.setRate(initialRate);
            player.setEventListener(event->{
                if(player!=current||!started||(inputOverride!=null&&inputOverride!=playbackInput))return;
                // Native clock events can arrive much more often than the one-second UI heartbeat.
                // They must not rebuild text/layout and publish a MediaSession state each time.
                if(handleClockEvent(event))return;
                if(!ready&&playbackInput.demuxOption!=null&&hasEmbeddedSubtitle(current,event)){
                    retryInput(current,PlaybackInput.NATIVE_FILE);
                    return;
                }
                if(event.type==MediaPlayer.Event.Buffering){boolean active=event.getBuffering()<100;measurements.buffering(active,android.os.SystemClock.elapsedRealtime());if(buffering==active)return;buffering=active;}
                if(event.type==MediaPlayer.Event.Paused){
                    cancelHoldSpeed();
                    measurements.playbackPaused(android.os.SystemClock.elapsedRealtime());
                }
                if(event.type==MediaPlayer.Event.Playing){
                    buffering=false;measurements.buffering(false,android.os.SystemClock.elapsedRealtime());
                    if(!ready){
                        ready=true;
                        for(int i=0;!externalPlayback&&i<subtitles.length();i++)current.addSlave(Media.Slave.Type.Subtitle,Uri.parse(bridge.url(subtitles.optJSONObject(i).optString("url"))),i==0);
                    }
                    if(usesGlVideo()){
                        org.videolan.libvlc.interfaces.IMedia.VideoTrack track=current.getCurrentVideoTrack();
                        if(track!=null){int[] size=vrVideo.setVideoSize(track.width,track.height);current.getVLCVout().setWindowSize(size[0],size[1]);}
                    }
                    updateVideoGeometry();scheduleHide();
                    current.setSpuDelay((long)(filePreferences.optDouble("subtitle_delay",0)*1_000_000));
                    if(pauseAfterStyleChange){pauseAfterStyleChange=false;current.pause();showControls(true);}
                    setPlaybackNotice(PlaybackDecoderPolicy.description(software?PlaybackDecoderPolicy.SOFTWARE:decoderMode),Notice.NONE);
                }
                if(event.type==MediaPlayer.Event.EncounteredError){
                    cancelHoldSpeed();
                    if(playbackInput!=PlaybackInput.STANDARD){
                        retryInput(current,PlaybackInput.STANDARD);
                    }else if(!software){
                        handler.post(()->{if(player==current && started){restartDecoder(true);setPlaybackNotice("正在改用软件解码重试…",Notice.LOADING);}});
                    }else {buffering=true;tick(false,false);showFinalPlaybackError();}
                }
                if(event.type==MediaPlayer.Event.Vout||event.type==MediaPlayer.Event.ESSelected)updateVideoGeometry();
                if(event.type==MediaPlayer.Event.EndReached&&!ending){
                    ending=true;cancelHoldSpeed();refreshGaze();handler.post(()->{if(player==current)onPlaybackEnded();});
                }
                updateProgress();
            });
        }catch(Exception exception){stopPlayback(false);error(exception);return;}
        if(!externalPlayback){final int ticket=generation;final long fileId=file.optLong("id");final double initial=resumeMs/1000.0;
        network.execute(()->{
            try {
                ProgressRecovery.flush(getApplicationContext(),api);
                JSONObject opened=api.post("/api/playback/start",new JSONObject().put("file_id",fileId));
                String id=opened.getString("session_id");
                runOnUiThread(()->{
                    if(isDestroyed()||ticket!=generation||player==null||!started) {
                        new Thread(()->{try{api.post("/api/playback/"+id+"/stop",new JSONObject().put("seq",0).put("position",initial).put("playing",false));}catch(Exception ignored){}},"playback-cleanup").start();
                    }else {session=id;progressRecovery=new ProgressRecovery.Session(fileId,opened);setPlaybackNotice("原画直传 · 播放进度同步至电脑",Notice.NONE);tick(false,false);}
                });
            } catch(Exception exception){runOnUiThread(()->{if(!isDestroyed())setPlaybackNotice("视频可播放，观看记录暂未连接："+exception.getMessage(),Notice.WARNING);});}
        });
        }
        if(externalPlayback&&!externalResumed){externalPlayWhenResumed=true;return;}
        beginDecoderPlayback();
    }
    private void beginDecoderPlayback(){if(player==null)return;if(focus())player.play();handler.removeCallbacks(heartbeat);handler.postDelayed(heartbeat,1000);}
    private void tick(boolean stop,boolean completed) {
        if(externalPlayback)return;
        if(player==null||session==null)return;
        if(!stop&&!pendingTick.compareAndSet(false,true))return;
        String id=session;ProgressRecovery.Session recovery=progressRecovery;double position=positionMs()/1000.0;
        if(completed)position=file.optDouble("duration");
        final boolean playing=player.isPlaying()&&!buffering;final long seq=++sequence;final boolean seeking=seekGuard>0;seekGuard=Math.max(0,seekGuard-1);
        double rate=player.getRate();double value=position;
        if(stop)session=null;
        network.execute(()->{
            try {
                JSONObject result=api.post("/api/playback/"+id+(stop?"/stop":"/tick"),new JSONObject().put("seq",seq).put("position",value)
                    .put("playing",playing).put("seeking",seeking).put("rate",rate).put("completed",completed));
                if(recovery!=null)ProgressRecovery.acknowledge(getApplicationContext(),api.connection,recovery,result);
            }catch(Exception exception){
                if(recovery!=null)ProgressRecovery.remember(getApplicationContext(),api.connection,recovery,value,completed);
                runOnUiThread(()->{if(!isDestroyed())setPlaybackNotice("进度同步失败，请检查局域网连接",Notice.WARNING);});
            }
            finally{if(!stop)pendingTick.set(false);}
        });
    }
    private void stopPlayback(boolean completed) {
        closeVrMarks();
        chromePlaying=null;
        if(vrVideo!=null)vrVideo.setGazePlayback(0,0);
        cancelHoldSpeed();
        handler.removeCallbacks(hideControls);
        handler.removeCallbacks(sampleBackdrop);
        if(backdrop!=null)backdrop.clear();
        hideSeekPreview();
        handler.removeCallbacks(heartbeat);
        if(controller!=null)controller.state(false,false,resumeMs,durationMs(),title.getText().toString());
        if(player!=null) {
            resumeMs=completed?0:positionMs();
            tick(true,completed);player.setEventListener(null);player.stop();
            if(playerGlRendering)player.getVLCVout().detachViews();else player.detachViews();
            player.release();player=null;
        }
        if(externalMedia!=null){externalMedia.close();externalMedia=null;}
        if(bridge!=null){bridge.close();bridge=null;}
        if(vlc!=null){vlc.release();vlc=null;}
        if(audio!=null)audio.abandonAudioFocusRequest(audioFocus);
    }
    private boolean focus(){return audio.requestAudioFocus(audioFocus)==android.media.AudioManager.AUDIOFOCUS_REQUEST_GRANTED;}
    private long positionMs(){if(!ready)return resumeMs;long value=player.getTime();return value>=0?value:lastPosition;}
    private long durationMs(){return player==null?0:Math.max(player.getLength(),(file==null?0:(long)(file.optDouble("duration")*1000)));}
    private String clock(long ms){long seconds=Math.max(0,ms/1000);return String.format(java.util.Locale.ROOT,"%d:%02d:%02d",seconds/3600,(seconds/60)%60,seconds%60);}
    private void updateProgress(){
        if(player==null)return;
        long position=positionMs();if(ready)lastPosition=position;
        long duration=durationMs();if(!dragging&&duration>0)seek.setProgress((int)(Math.max(0,position)*10000/duration));
        if(vrEnabled)vrVideo.setGazePlayback(position,ready&&player.isSeekable()?duration:0);
        seek.setEnabled(player.isSeekable());renderPlaybackState(player.isPlaying());
        time.setText(clock(position)+" / "+clock(duration));
        if(portraitControls&&!holdSpeed.active())transportControls.setVisibility(controlsVisible?View.VISIBLE:View.GONE);
        // Buffering during a rate change can be transient. Only cancel a pending hold here.
        if(buffering)handler.removeCallbacks(beginHoldSpeed);
        if(!swipeSeeking)gestureHint.setVisibility(View.GONE);
        refreshBufferingIndicator();
        if(controller!=null)controller.state(player.isPlaying(),buffering,position,duration,title.getText().toString());

    }
    private void renderPlaybackState(boolean playing){
        ((PlaybackIconButton)pause).setSymbol(playing?"pause":"play",playing?"暂停":"播放");if(centerPause!=null)centerPause.setSymbol(playing?"pause":"play",playing?"暂停":"播放");if(noticePause!=null)noticePause.setSymbol(playing?"pause":"play",playing?"暂停":"播放");
        if(transportControls!=null&&!holdSpeed.active())transportControls.setVisibility(controlsVisible&&portraitControls?View.VISIBLE:View.GONE);
        Boolean previous=chromePlaying;
        chromePlaying=playing;
        if(previous==null||previous!=playing){
            boolean vrImmersive=vrEnabled&&vrHeadset&&!controlsVisible;
            if(!playing&&previous!=null&&!holdSpeed.active()&&!vrImmersive)showControls(true,true);
            if(previous!=null&&!buffering&&!holdSpeed.active())showPlaybackFeedback(playing);
            scheduleHide();
        }
    }
    private boolean handleClockEvent(MediaPlayer.Event event){
        if(event.type==MediaPlayer.Event.TimeChanged){
            if(player!=null)measurements.progress(event.getTimeChanged(),player.isPlaying(),android.os.SystemClock.elapsedRealtime());
            return true;
        }
        return event.type==MediaPlayer.Event.PositionChanged;
    }
    private void restartDecoder(boolean useSoftware){
        generation++;setNavigationPending(false);stopPlayback(false);software=useSoftware;startPlayback();
    }
    private void setVrImmersive(boolean enabled){applyOrientation();showControls(!enabled);}
    private boolean vrInputAvailable(){
        return vrEnabled&&playerForeground&&hasWindowFocus()&&!smallWindow()&&!navigationPending&&!ending;
    }
    private void refreshGaze(){
        if(!vrInputAvailable()||controlsVisible)stopQuick();
        if(!vrInputAvailable())closeVrMarks();
        if(vrVideo!=null)vrVideo.setGazeAllowed(vrInputAvailable()&&!controlsVisible);
    }
    private ViewingMode viewingMode(){
        if(panoramaWindow)return ViewingMode.PANORAMA_WINDOW;
        if(vrCinema)return ViewingMode.CINEMA;
        return vrEnabled?ViewingMode.VR180:ViewingMode.NORMAL;
    }
    private void toggleViewingMode(){
        switch(viewingMode()){
            case NORMAL: vrHeadset=true; switchViewingMode(ViewingMode.CINEMA); break;
            case CINEMA: switchViewingMode(ViewingMode.NORMAL); break;
            case VR180: switchViewingMode(ViewingMode.PANORAMA_WINDOW); break;
            case PANORAMA_WINDOW: vrHeadset=true; switchViewingMode(ViewingMode.VR180); break;
        }
    }
    private void setAdjustingView(boolean adjusting){
        adjustingView=panoramaWindow&&adjusting;
        vrVideo.setWindowAdjusting(adjustingView);
        refreshViewingActions();
    }
    private void refreshViewingActions(){
        if(viewingAction==null)return;
        String label;
        switch(viewingMode()){
            case CINEMA: label="退出影院"; break;
            case VR180: label="普通观看"; break;
            case PANORAMA_WINDOW: label="VR 观看"; break;
            default: label="VR 影院";
        }
        // Keep both primary actions reachable beside the title even with large system text.
        boolean compact=controlWidth>0&&(controlFont>1.35f||controlWidth<dp(360)
            ||!portraitControls&&controlWidth<dp(620));
        styleViewingAction(viewingAction,label,vrEnabled?"projection":"eyes",compact);
        adjustViewAction.setVisibility(panoramaWindow?View.VISIBLE:View.GONE);
        adjustViewAction.setSelected(adjustingView);
        styleViewingAction(adjustViewAction,adjustingView?"完成调整":"调整视角","recenter",compact);
    }
    private void styleViewingAction(Button button,String label,String icon,boolean compact){
        PlayerChrome.quiet(button,icon,false);
        button.setSingleLine(true);
        button.setText(compact?"":label);
        button.setContentDescription(label);
        button.setTooltipText(label);
    }
    private void setVrEnabled(boolean enabled){setVrMode(enabled,false);}
    private void setVrMode(boolean enabled,boolean cinema){
        switchViewingMode(cinema?ViewingMode.CINEMA:enabled?ViewingMode.VR180:ViewingMode.NORMAL);
    }
    private void switchViewingMode(ViewingMode next){
        ViewingMode previous=viewingMode();
        if(previous==next)return;
        if(controller!=null)controller.clearHeld();
        flushRemoteView();
        boolean useGl=next!=ViewingMode.NORMAL||beauty.enabled&&!beautyUnavailable;
        boolean reopen=player==null||playerGlRendering!=useGl;
        if(reopen){
            if(player!=null&&ready&&!player.isPlaying())pauseAfterStyleChange=true;
            if(loadCancellation==null){
                generation++;
                setNavigationPending(false);
            }
            stopPlayback(false);
        }
        vrEnabled=next==ViewingMode.CINEMA||next==ViewingMode.VR180;
        vrCinema=next==ViewingMode.CINEMA;
        panoramaWindow=next==ViewingMode.PANORAMA_WINDOW;
        adjustingView=false;
        updateRenderMode();
        vrVideo.configure(vrFish,vrHeadset,vrSwap,vrTracking);
        boolean keepDirection=(previous==ViewingMode.VR180&&panoramaWindow)
            ||(previous==ViewingMode.PANORAMA_WINDOW&&next==ViewingMode.VR180);
        if(!keepDirection)vrVideo.recenter();
        refreshViewingActions();
        refreshVrToolbar();
        setVrImmersive(vrEnabled&&vrHeadset);
        if(reopen)startPlayback();else updateProgress();
    }
    private void vrSettings(){
        final AlertDialog[] vrDialog={null};
        LinearLayout choices=MediaStyle.actionColumn(this);choices.setTag("playerVrSettings");choices.setPadding(dp(16),dp(16),dp(16),dp(16));
        android.widget.RadioGroup modes=new android.widget.RadioGroup(this);
        android.widget.RadioButton normal=new android.widget.RadioButton(this),panorama=new android.widget.RadioButton(this),cinema=new android.widget.RadioButton(this);
        normal.setId(View.generateViewId());normal.setText("普通播放");
        panorama.setId(View.generateViewId());panorama.setText("VR180（左右 3D）");
        cinema.setId(View.generateViewId());cinema.setText("VR 影院（普通视频）");cinema.setTag("vrCinemaMode");
        android.widget.RadioButton window=new android.widget.RadioButton(this);
        window.setId(View.generateViewId());window.setText("VR180 普通观看（单眼平面）");
        modes.addView(normal);modes.addView(panorama);modes.addView(cinema);modes.addView(window);
        modes.check(panoramaWindow?window.getId():vrCinema?cinema.getId():vrEnabled?panorama.getId():normal.getId());choices.addView(modes);
        TextView info=new TextView(this);choices.addView(info);
        CheckBox fish=new CheckBox(this);fish.setText("鱼眼模式（关闭为标准等距柱状投影）");fish.setChecked(vrFish);choices.addView(fish);
        CheckBox headset=new CheckBox(this);headset.setText("双眼观看（关闭为单屏预览）");headset.setChecked(vrHeadset);choices.addView(headset);
        CheckBox swap=new CheckBox(this);swap.setText("交换左右眼");swap.setChecked(vrSwap);choices.addView(swap);
        CheckBox tracking=new CheckBox(this);tracking.setText(vrVideo.hasTracking()?"陀螺仪转向":"此设备无旋转传感器，使用触摸转向");tracking.setChecked(vrTracking&&vrVideo.hasTracking());tracking.setEnabled(vrVideo.hasTracking());choices.addView(tracking);
        Runnable updateModeSettings=()->{
            boolean vr180=panorama.isChecked()||window.isChecked();
            fish.setEnabled(vr180);swap.setEnabled(vr180);
            headset.setEnabled(!window.isChecked());tracking.setEnabled(!window.isChecked()&&vrVideo.hasTracking());
            info.setText(cinema.isChecked()?"按 Select／View 或单独长按方向中键后松开，显示或隐藏影院进度条。看向目标时间并停留 1.5 秒即可跳转。进度条显示时按方向下打开书签，左右选择，中键确认。"
                :window.isChecked()?"以固定视角观看，点播放器上的「调整视角」可拖动取景。"
                :vr180?"180° 全景 · 左右 3D。按 Select／View 或单独长按方向中键后松开，显示或隐藏 VR 进度条。看向目标时间并停留 1.5 秒即可跳转。进度条显示时按方向下打开书签，左右选择，中键确认。":"戴手机 VR 眼镜观看普通视频时，可选择 VR 影院。");
        };
        modes.setOnCheckedChangeListener((group,id)->updateModeSettings.run());updateModeSettings.run();
        CheckBox invertPitch=new CheckBox(this);invertPitch.setText("反转陀螺仪上下方向");invertPitch.setChecked(vrVideo.getTrackingInvertPitch());choices.addView(invertPitch);
        TextView sensitivityLabel=new TextView(this);choices.addView(sensitivityLabel);
        SeekBar sensitivity=new SeekBar(this);sensitivity.setContentDescription("陀螺仪灵敏度");sensitivity.setMax(125);sensitivity.setProgress(Math.round(vrVideo.getTrackingSensitivity()*100)-25);choices.addView(sensitivity);
        TextView smoothingLabel=new TextView(this);choices.addView(smoothingLabel);
        SeekBar smoothing=new SeekBar(this);smoothing.setContentDescription("陀螺仪平滑");smoothing.setMax(150);smoothing.setProgress(vrVideo.getTrackingSmoothing());choices.addView(smoothing);
        Runnable updateTrackingLabels=()->{sensitivityLabel.setText("陀螺仪灵敏度："+(sensitivity.getProgress()+25)+"%（头显建议 100%）");smoothingLabel.setText("平滑时间："+smoothing.getProgress()+" ms（默认 40，越高越稳、延迟越大）");};updateTrackingLabels.run();
        SeekBar.OnSeekBarChangeListener trackingChange=new SeekBar.OnSeekBarChangeListener(){public void onStartTrackingTouch(SeekBar bar){}public void onProgressChanged(SeekBar bar,int value,boolean user){updateTrackingLabels.run();}public void onStopTrackingTouch(SeekBar bar){}};
        sensitivity.setOnSeekBarChangeListener(trackingChange);smoothing.setOnSeekBarChangeListener(trackingChange);
        CheckBox swipeMode=new CheckBox(this);swipeMode.setText("单指横滑调进度（关闭后拖动转向）");swipeMode.setChecked(vrSwipeSeek);choices.addView(swipeMode);
        Button center=MediaStyle.action(this);center.setText("回正朝向");MediaStyle.button(center,false,false,false);center.setOnClickListener(v->vrVideo.recenter());choices.addView(center);
        Button reset=MediaStyle.action(this);reset.setText("恢复初始位置及默认缩放");MediaStyle.button(reset,false,false,false);choices.addView(reset);
        TextView fovLabel=new TextView(this);fovLabel.setText("视场角（50°–110°，默认 90°）");choices.addView(fovLabel);
        SeekBar fov=new SeekBar(this);fov.setMax(60);fov.setProgress(Math.round(vrVideo.getFov())-50);choices.addView(fov);
        reset.setOnClickListener(v->{vrVideo.recenter();fov.setProgress(40);vrVideo.setFov(90);saveFov(90);});
        fov.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener(){
            public void onStartTrackingTouch(SeekBar b){}
            public void onProgressChanged(SeekBar b,int value,boolean user){if(user){vrVideo.setFov(value+50);saveFov(value+50);}}
            public void onStopTrackingTouch(SeekBar b){}
        });
        if(filePreferences.has("_vr_inherited")){
            Button directoryReset=MediaStyle.action(this);directoryReset.setText("恢复目录 VR 预设（清除本片覆盖）");MediaStyle.button(directoryReset,false,false,false);
            directoryReset.setOnClickListener(view->{if(vrDialog[0]!=null)vrDialog[0].dismiss();restoreDirectoryVrPreferences();});choices.addView(directoryReset);
        }
        ScrollView scroll=new ScrollView(this);scroll.addView(choices);
        vrDialog[0]=showDialog(new AlertDialog.Builder(this).setTitle("VR 播放设置").setView(scroll).setPositiveButton("应用",(d,w)->{
            vrFish=fish.isChecked();vrHeadset=headset.isChecked();vrSwap=swap.isChecked();vrTracking=tracking.isChecked();vrSwipeSeek=swipeMode.isChecked();
            vrVideo.setSwipeSeeking(vrSwipeSeek);
            getSharedPreferences("playback",0).edit().putBoolean("vr_fish",vrFish).putBoolean("vr_headset",vrHeadset)
                .putBoolean("vr_swap",vrSwap).putBoolean("vr_tracking",vrTracking).putBoolean("vr_swipe_seek",vrSwipeSeek).putInt("vr_fov",fov.getProgress()+50).apply();
            getSharedPreferences("playback",0).edit().putFloat("vr_tracking_sensitivity",(sensitivity.getProgress()+25)/100f).putInt("vr_tracking_smoothing",smoothing.getProgress()).putBoolean("vr_tracking_invert_pitch",invertPitch.isChecked()).apply();
            vrVideo.setTrackingParameters((sensitivity.getProgress()+25)/100f,smoothing.getProgress(),invertPitch.isChecked());
            vrVideo.configure(vrFish,vrHeadset,vrSwap,vrTracking);vrVideo.setFov(fov.getProgress()+50);refreshVrToolbar();
            if(window.isChecked())switchViewingMode(ViewingMode.PANORAMA_WINDOW);
            else setVrMode(!normal.isChecked(),cinema.isChecked());
            setVrImmersive(vrEnabled&&vrHeadset);
            saveVrPreferences();
        }).setNegativeButton("取消",null));
    }
    private long durationFromFile(){return file==null?0:(long)(file.optDouble("duration")>0?file.optDouble("duration")*1000:864_000_000);}
    private void updateRenderMode(){
        if(vrVideo==null)return;
        boolean before=vrVideo.getVisibility()==View.VISIBLE,after=usesGlVideo();
        if(before&&!after&&started)vrVideo.onPause();
        vrVideo.setProjection(!vrEnabled&&!panoramaWindow,vrCinema,panoramaWindow);
        video.setVisibility(after?View.GONE:View.VISIBLE);vrVideo.setVisibility(after?View.VISIBLE:View.GONE);
        // Switching flat/VR can keep the same window size and the same GL surface.
        // Recompute viewport and chrome even when the measure specs are unchanged.
        controlWidth=-1;if(root!=null)root.requestLayout();
        if(!before&&after&&started)vrVideo.onResume();
        refreshBeauty();
    }
    private void refreshBeauty(){
        if(beautyControl==null)return;
        // Beauty belongs to the picture options; its state remains visible when that sheet opens.
        boolean on=beauty.enabled&&!beautyUnavailable;
        beautyControl.setText("实时美颜");
        beautyControl.setTextColor(on?PlayerChrome.accent():PlayerChrome.text());
        beautyControl.setContentDescription(on?"实时美颜，已开启":"实时美颜");
    }
    private void beautySettings(){
        if(file==null&&!externalPlayback){Toast.makeText(this,"请先打开视频",Toast.LENGTH_SHORT).show();return;}
        LinearLayout fields=new LinearLayout(this);fields.setOrientation(LinearLayout.VERTICAL);fields.setPadding(dp(20),dp(8),dp(20),dp(8));
        CheckBox enabled=new CheckBox(this);enabled.setText("开启实时美颜");enabled.setChecked(beauty.enabled);fields.addView(enabled);
        TextView smoothLabel=label("",14),brightLabel=label("",14);
        SeekBar smoothing=new SeekBar(this),brighten=new SeekBar(this);smoothing.setMax(100);brighten.setMax(100);
        smoothing.setContentDescription("磨皮强度");brighten.setContentDescription("肤色提亮");
        smoothing.setProgress(Math.round(beauty.smoothing*100));brighten.setProgress(Math.round(beauty.brighten*100));
        Runnable labels=()->{smoothLabel.setText("磨皮强度 · "+smoothing.getProgress());brightLabel.setText("肤色提亮 · "+brighten.getProgress());};labels.run();
        SeekBar.OnSeekBarChangeListener change=new SeekBar.OnSeekBarChangeListener(){public void onStartTrackingTouch(SeekBar b){}public void onProgressChanged(SeekBar b,int n,boolean user){labels.run();}public void onStopTrackingTouch(SeekBar b){}};
        smoothing.setOnSeekBarChangeListener(change);brighten.setOnSeekBarChangeListener(change);
        fields.addView(smoothLabel);fields.addView(smoothing);fields.addView(brightLabel);fields.addView(brighten);
        fields.addView(label((externalPlayback?"仅本次外部播放生效，不修改原视频。":"按当前视频记忆，不修改原视频。")+"基于肤色估计，不含瘦脸、大眼；卡顿或色彩异常时关闭。普通视频首次开关美颜会切换渲染通道并保留播放位置。",13));
        ScrollView scroll=new ScrollView(this);scroll.addView(fields);
        showDialog(new AlertDialog.Builder(this).setTitle("实时美颜").setView(scroll).setPositiveButton("应用",(dialog,which)->{
            try{
                boolean before=usesGlVideo(),paused=player!=null&&!player.isPlaying();
                boolean after=vrEnabled||panoramaWindow||enabled.isChecked()&&!beautyUnavailable;
                if(before!=after)stopPlayback(false);
                JSONObject value=new JSONObject().put("enabled",enabled.isChecked()).put("smoothing",smoothing.getProgress()).put("brighten",brighten.getProgress());
                filePreferences.put("beauty",value);beauty=new BeautySettings(value);vrVideo.setBeauty(beauty);changedPreferences();updateRenderMode();
                if(before!=after){pauseAfterStyleChange=paused;startPlayback();}
                if(beautyUnavailable&&beauty.enabled)Toast.makeText(this,"此设备 GPU 渲染不可用，美颜未启用",Toast.LENGTH_LONG).show();
            }catch(Exception error){featureError(error);}
        }).setNegativeButton("取消",null));
    }
    private String preferenceKey(long id){return api.connection.base+"#"+id;}
    private JSONObject readPreferences(long id,Api.Cancellation cancellation)throws Exception{
        JSONObject local=new JSONObject();try{local=new JSONObject(getSharedPreferences("media-preferences",0).getString(preferenceKey(id),"{}"));}catch(Exception ignored){}
        try{JSONObject remote=api.get("/api/files/"+id+"/preferences",cancellation);if(remote.length()>0||local.has("_vr_inherited")){
            JSONObject oldVr=local.optJSONObject("vr"),remoteVr=remote.optJSONObject("vr");
            if(oldVr!=null&&!local.has("_vr_inherited")&&!remote.has("_vr_inherited")){if(remoteVr==null){remoteVr=new JSONObject();remote.put("vr",remoteVr);}for(String key:new String[]{"tracking_sensitivity","tracking_smoothing","tracking_invert_pitch"})if(!remoteVr.has(key)&&oldVr.has(key))remoteVr.put(key,oldVr.get(key));}
            if(!remote.has("beauty")&&local.has("beauty"))remote.put("beauty",local.get("beauty"));
            local=remote;
        }}catch(Exception ignored){/* Per-file local settings also work with older servers. */}
        cancellation.check();return local;
    }
    private double bounded(JSONObject value,String key,double fallback,double low,double high){double number=value.optDouble(key,fallback);return Double.isFinite(number)?Math.max(low,Math.min(high,number)):fallback;}
    private void applyFilePreferences(){
        beauty=new BeautySettings(filePreferences.optJSONObject("beauty"));vrVideo.setBeauty(beauty);updateRenderMode();
        JSONObject vr=filePreferences.optJSONObject("vr");if(vr==null)vr=new JSONObject();android.content.SharedPreferences defaults=getSharedPreferences("playback",0);
        vrFish=vr.optBoolean("fish",defaults.getBoolean("vr_fish",false));if(!vrCinema)vrHeadset=vr.optBoolean("headset",defaults.getBoolean("vr_headset",false));vrSwap=vr.optBoolean("swap",defaults.getBoolean("vr_swap",false));
        vrTracking=vr.optBoolean("tracking",defaults.getBoolean("vr_tracking",true));vrSwipeSeek=vr.optBoolean("swipe_seek",defaults.getBoolean("vr_swipe_seek",true));
        vrVideo.configure(vrFish,vrHeadset,vrSwap,vrTracking);vrVideo.setSwipeSeeking(vrSwipeSeek);vrVideo.setFov((float)bounded(vr,"fov",defaults.getInt("vr_fov",90),50,110));
        vrVideo.setTrackingParameters((float)bounded(vr,"tracking_sensitivity",defaults.getFloat("vr_tracking_sensitivity",vrHeadset?1f:.75f),.25,1.5),(int)bounded(vr,"tracking_smoothing",defaults.getInt("vr_tracking_smoothing",40),0,150),vr.optBoolean("tracking_invert_pitch",defaults.getBoolean("vr_tracking_invert_pitch",false)));
        vrVideo.setViewAngles((float)bounded(vr,"yaw",0,-180,180),(float)bounded(vr,"pitch",0,-85,85));refreshVrToolbar();setVrImmersive(vrEnabled&&vrHeadset);
        try{vrPreferenceBaseline=currentVrPreferences();}catch(Exception error){featureError(error);}
    }
    private JSONObject currentVrPreferences() throws org.json.JSONException {
        return new JSONObject().put("fish",vrFish).put("headset",vrHeadset).put("swap",vrSwap).put("tracking",vrTracking).put("swipe_seek",vrSwipeSeek)
            .put("fov",vrVideo.getFov()).put("yaw",vrVideo.getViewYaw()).put("pitch",vrVideo.getViewPitch()).put("tracking_sensitivity",vrVideo.getTrackingSensitivity()).put("tracking_smoothing",vrVideo.getTrackingSmoothing()).put("tracking_invert_pitch",vrVideo.getTrackingInvertPitch());
    }
    private void saveVrPreferences(){
        if(file==null)return;
        try{
            JSONObject current=currentVrPreferences();
            VrPreferencePatch.record(filePreferences,vrPreferenceBaseline,current);
            vrPreferenceBaseline=new JSONObject(current.toString());changedPreferences();
        }catch(Exception error){featureError(error);}
    }
    private void flushRemoteView(){
        if(!remoteViewPending)return;
        remoteViewPending=false;handler.removeCallbacks(persistRemoteView);saveVrPreferences();
    }
    private void restoreDirectoryVrPreferences(){
        if(file==null||api==null)return;
        flushPreferences();final long id=file.optLong("id");final int ticket=generation;
        network.execute(()->{
            try{
                JSONObject effective=api.post("/api/files/"+id+"/preferences",new JSONObject().put("vr",JSONObject.NULL));
                runOnUiThread(()->{
                    if(isDestroyed()||ticket!=generation||file==null||file.optLong("id")!=id)return;
                    filePreferences=effective;preferencesDirty=false;handler.removeCallbacks(persistPreferences);applyFilePreferences();
                    getSharedPreferences("media-preferences",0).edit().putString(preferenceKey(id),effective.toString()).apply();
                    Toast.makeText(this,"已恢复目录 VR 预设",Toast.LENGTH_SHORT).show();
                });
            }catch(Exception error){featureError(error);}
        });
    }
    private void changedPreferences(){
        if(externalPlayback)return;
        if(file==null)return;preferencesDirty=true;getSharedPreferences("media-preferences",0).edit().putString(preferenceKey(file.optLong("id")),filePreferences.toString()).apply();
        handler.removeCallbacks(persistPreferences);handler.postDelayed(persistPreferences,600);
    }
    private void flushPreferences(){
        flushRemoteView();
        if(externalPlayback){handler.removeCallbacks(persistPreferences);preferencesDirty=false;return;}
        handler.removeCallbacks(persistPreferences);if(!preferencesDirty||file==null||api==null)return;preferencesDirty=false;
        long id=file.optLong("id");final String value;
        try{value=VrPreferencePatch.upload(filePreferences).toString();}catch(Exception error){featureError(error);return;}
        network.execute(()->{try{api.post("/api/files/"+id+"/preferences",new JSONObject(value));}catch(Exception error){runOnUiThread(()->{if(!isDestroyed())Toast.makeText(this,"设置已保存在本机，服务端同步失败",Toast.LENGTH_SHORT).show();});}});
    }
    private void featureError(Exception error){runOnUiThread(()->{if(!isDestroyed())Toast.makeText(this,error.getMessage(),Toast.LENGTH_LONG).show();});}
    private void subtitleSettings(){
        if(file==null&&!externalPlayback)return;LinearLayout fields=new LinearLayout(this);fields.setOrientation(LinearLayout.VERTICAL);fields.setPadding(dp(20),0,dp(20),0);
        EditText delay=new EditText(this),size=new EditText(this),position=new EditText(this);
        fields.addView(label("延后秒数（负数提前，±600 秒）",14));delay.setInputType(android.text.InputType.TYPE_CLASS_NUMBER|android.text.InputType.TYPE_NUMBER_FLAG_DECIMAL|android.text.InputType.TYPE_NUMBER_FLAG_SIGNED);delay.setText(String.valueOf(filePreferences.optDouble("subtitle_delay",0)));fields.addView(delay);
        fields.addView(label("字号（12–64）",14));size.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);size.setText(String.valueOf(filePreferences.optInt("subtitle_size",22)));fields.addView(size);
        fields.addView(label("垂直位置（5–95%，数值大更靠下）",14));position.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);position.setText(String.valueOf(filePreferences.optInt("subtitle_position",90)));fields.addView(position);
        fields.addView(label(externalPlayback?"仅本次外部播放生效，重建内核时保留位置；ASS 自带样式可能优先。":"按视频记忆。字号和位置应用时重建播放内核并保留位置；ASS 自带样式可能优先。",13));
        ScrollView scroll=new ScrollView(this);scroll.addView(fields);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("字幕同步与样式").setView(scroll).setPositiveButton("应用",null).setNegativeButton("取消",null).create();dialog.show();MediaStyle.dialogActions(dialog);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view->{try{
            double seconds=Double.parseDouble(delay.getText().toString());int font=Integer.parseInt(size.getText().toString()),vertical=Integer.parseInt(position.getText().toString());
            if(!Double.isFinite(seconds)||Math.abs(seconds)>600||font<12||font>64||vertical<5||vertical>95)throw new Exception("请输入范围内的字幕参数");
            boolean restart=font!=filePreferences.optInt("subtitle_size",22)||vertical!=filePreferences.optInt("subtitle_position",90);
            filePreferences.put("subtitle_delay",seconds).put("subtitle_size",font).put("subtitle_position",vertical);changedPreferences();
            if(player!=null){if(restart){boolean paused=!player.isPlaying();restartDecoder(software);pauseAfterStyleChange=paused;}else player.setSpuDelay((long)(seconds*1_000_000));}dialog.dismiss();
        }catch(Exception error){featureError(error);}});
    }
    private void addBookmark(){
        if(!requireLibrary("添加书签"))return;
        if(file==null||player==null)return;long id=file.optLong("id"),moment=positionMs();LinearLayout fields=new LinearLayout(this);fields.setOrientation(LinearLayout.VERTICAL);fields.setPadding(dp(20),0,dp(20),0);
        EditText name=new EditText(this);name.setHint("名称（可留空）");name.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(120)});fields.addView(name);
        EditText note=new EditText(this);note.setHint("备注（可留空）");note.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(2000)});fields.addView(note);
        showDialog(new AlertDialog.Builder(this).setTitle("添加书签 · "+clock(moment)).setView(fields).setPositiveButton("保存",(d,w)->{
            String title=name.getText().toString(),description=note.getText().toString();
            network.execute(()->{try{api.post("/api/files/"+id+"/bookmarks",new JSONObject().put("position",moment/1000.0).put("title",title).put("note",description));runOnUiThread(()->{if(!isDestroyed())Toast.makeText(this,"书签已保存，截图在电脑后台生成",Toast.LENGTH_SHORT).show();});}catch(Exception error){featureError(error);}});
        }).setNegativeButton("取消",null));
    }
    private void showBookmarks(){
        if(!requireLibrary("书签"))return;
        if(file==null)return;long id=file.optLong("id");network.execute(()->{try{JSONArray items=api.get("/api/files/"+id+"/bookmarks").getJSONArray("items");runOnUiThread(()->{
            if(isDestroyed()||file==null||file.optLong("id")!=id)return;if(items.length()==0){Toast.makeText(this,"还没有书签，可在播放设置中添加当前时间点",Toast.LENGTH_SHORT).show();return;}String[] names=new String[items.length()];for(int i=0;i<items.length();i++){JSONObject item=items.optJSONObject(i);names[i]=clock((long)(item.optDouble("position")*1000))+" · "+item.optString("title")+"\n"+item.optString("note");}
            AlertDialog dialog=new AlertDialog.Builder(this).setTitle("书签：点击跳转，长按删除").setItems(names,(d,index)->seekTo((long)(items.optJSONObject(index).optDouble("position")*1000))).setNegativeButton("关闭",null).create();dialog.show();MediaStyle.dialogActions(dialog);
            dialog.getListView().setOnItemLongClickListener((parent,view,index,row)->{String mark=items.optJSONObject(index).optString("id");showDialog(new AlertDialog.Builder(this).setTitle("书签操作").setItems(new String[]{"重新生成截图","删除书签"},(choice,selected)->network.execute(()->{try{api.post("/api/bookmarks/"+mark+(selected==0?"/capture":"/delete"),new JSONObject());runOnUiThread(()->{dialog.dismiss();if(!isDestroyed())showBookmarks();});}catch(Exception error){featureError(error);}})));return true;});
        });}catch(Exception error){featureError(error);}});
    }
    private void diagnostics(){
        TextView text=label("正在读取播放信息…",14);text.setTextIsSelectable(true);text.setPadding(dp(20),dp(12),dp(20),dp(12));ScrollView scroll=new ScrollView(this);scroll.addView(text);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("播放诊断").setView(scroll).setPositiveButton("关闭",null).setNeutralButton("复制",(d,w)->{
            android.content.ClipboardManager clipboard=(android.content.ClipboardManager)getSystemService(CLIPBOARD_SERVICE);clipboard.setPrimaryClip(android.content.ClipData.newPlainText("Lumen 播放诊断",text.getText()));}).create();
        Runnable update=new Runnable(){
            PlaybackBridge observedBridge;
            PlaybackMeasurements.Sample sample=new PlaybackMeasurements.Sample();
            public void run(){
                if(!dialog.isShowing()||player==null)return;
                if(bridge!=observedBridge){observedBridge=bridge;sample=new PlaybackMeasurements.Sample();}
                long now=android.os.SystemClock.elapsedRealtime();
                StringBuilder data=new StringBuilder("内核：LibVLC\n解码策略：").append(PlaybackDecoderPolicy.description(software?PlaybackDecoderPolicy.SOFTWARE:decoderMode))
                    .append("（内核未公开实际硬解状态）\n画面输出：").append(playerGlRendering?"OpenGL（VR / 美颜）":"SurfaceView（普通播放）");
                if(externalPlayback)data.append("\n来源：其他应用 · 独立播放（不连接媒体库）");
                org.videolan.libvlc.interfaces.IMedia.VideoTrack track=player.getCurrentVideoTrack();
                if(track!=null)data.append("\n视频：").append(track.codec).append(" · ").append(track.width).append('×').append(track.height).append(String.format(java.util.Locale.ROOT," · %.2f fps",track.frameRateNum/(double)Math.max(1,track.frameRateDen)));
                org.videolan.libvlc.interfaces.IMedia.Stats stats=null;
                org.videolan.libvlc.interfaces.IMedia media=player.getMedia();
                if(media!=null){try{stats=media.getStats();}finally{media.release();}}
                PlaybackBridge.Stats transfer=bridge==null?null:bridge.snapshot();
                if(stats!=null){
                    data.append("\n已解码帧：").append(stats.decodedVideo).append("\n已显示帧：").append(stats.displayedPictures).append("\n丢帧：").append(stats.lostPictures);
                    data.append("\n帧计数来自内核，不能用解码 / 显示总数之比判断丢帧。");
                }
                if(transfer!=null){
                    sample.update(now,transfer.videoBytesRead,stats==null?0:stats.displayedPictures,stats==null?0:stats.lostPictures);
                    data.append(sample.ready?String.format(java.util.Locale.ROOT,"\n局域网读取：%.2f MiB/s",sample.mebibytesPerSecond):"\n局域网读取：采样中…");
                    if(sample.ready&&stats!=null)data.append(String.format(java.util.Locale.ROOT,"\n近一秒显示：%.1f fps · 新增丢帧：%d",sample.displayedPerSecond,sample.newlyLost));
                    data.append(String.format(java.util.Locale.ROOT,"\n累计视频读取：%.1f MiB",transfer.videoBytesRead/1048576.0));
                    data.append("\n活动视频连接：").append(transfer.activeVideoRequests).append(" · Range 请求：").append(transfer.rangeRequests);
                    data.append(getString(R.string.player_diagnostics_upstream_cache,transfer.upstreamVideoRequests,transfer.cacheHits));
                    data.append(getString(R.string.player_diagnostics_cache_supply,transfer.cachedVideoBytes/1048576.0));
                    if(transfer.lastResponseMillis>=0)data.append("\n最近响应：HTTP ").append(transfer.lastResponseCode).append(" · ").append(transfer.lastResponseMillis).append(" ms（响应头）");
                    data.append("\n读取速度为服务端视频正文，缓存在手机时可能暂为 0。");
                }else data.append("\n局域网读取：不可用");
                data.append(String.format(java.util.Locale.ROOT,"\n缓冲：%d 次 · 累计 %.1f 秒（含首次加载）",measurements.bufferingCount,measurements.bufferingMs(now)/1000.0));
                measurements.finishElapsedSpeedChange(now);
                appendSpeedChange(data,"长按切入",measurements.holdStart);
                appendSpeedChange(data,"松手或取消恢复",measurements.holdRestore);
                if(measurements.seeking())data.append("\n最近跳转：等待恢复播放…");
                else if(measurements.lastSeekMs>=0)data.append("\n跳转后进度响应：").append(measurements.lastSeekMs).append(" ms（目标附近进度推进，非首帧实测）");
                data.append("\n状态：").append(buffering?"缓冲":player.isPlaying()?"播放":"暂停").append("\n播放位置：").append(clock(positionMs())).append("\n字幕延后：").append(filePreferences.optDouble("subtitle_delay",0)).append(" 秒\n诊断不包含文件路径、服务器地址或访问密钥。");
                text.setText(data);handler.postDelayed(this,1000);
            }
        };dialog.setOnDismissListener(d->handler.removeCallbacks(update));dialog.show();MediaStyle.dialogActions(dialog);handler.post(update);
    }
    private void appendSpeedChange(StringBuilder data,String label,PlaybackMeasurements.SpeedChange change){
        if(change==null)return;
        data.append('\n').append(label).append(' ').append(change.rate).append('×');
        if(change.outcome==null)data.append(" · 切换中");
        else switch(change.outcome){
            case APPLIED->data.append(" · 倍速已确认");
            case INTERRUPTED->data.append(" · 中途结束");
            case SUBMITTED->data.append(" · 已发送，未经内核确认");
            case FAILED->data.append(" · 倍速请求失败");
        }
        if(change.progressMs>=0)data.append(" · 进度推进 ").append(change.progressMs).append(" ms（内核事件）");
        else if(!change.pending)data.append(" · 观测期间无进度推进");
        if(change.pending)data.append(" · 正在采样");
        else data.append(" · 新增缓冲 ").append(change.bufferingStarts).append(" 次 · 缓冲 ").append(change.bufferedMs).append(" ms");
    }
    private void decoder(){
        int selected=software?PlaybackDecoderPolicy.SOFTWARE:decoderMode;
        showDialog(new AlertDialog.Builder(this).setTitle("解码模式（保留播放位置）")
            .setSingleChoiceItems(new String[]{"自动：MediaCodec NDK 硬件优先","兼容：MediaCodec JNI 硬件优先","软件：耗电更高，4K 可能不流畅"},selected,(dialog,index)->{
                dialog.dismiss();applyDecoderMode(index);
            }).setNegativeButton("取消",null));
    }
    private void applyDecoderMode(int mode){
        if(mode<PlaybackDecoderPolicy.AUTOMATIC||mode>PlaybackDecoderPolicy.SOFTWARE)return;
        pauseAfterStyleChange=player!=null&&!player.isPlaying();
        decoderMode=mode;PlaybackDecoderPolicy.save(getSharedPreferences("playback",0),mode);
        restartDecoder(mode==PlaybackDecoderPolicy.SOFTWARE);
    }
    private void tracks(boolean captions){
        if(player==null)return;
        MediaPlayer.TrackDescription[] tracks=captions?player.getSpuTracks():player.getAudioTracks();
        if(tracks==null||tracks.length==0){Toast.makeText(this,"暂无可选轨道，请等待视频载入",Toast.LENGTH_SHORT).show();return;}
        String[] names=new String[tracks.length];int selected=-1;int active=captions?player.getSpuTrack():player.getAudioTrack();
        for(int i=0;i<tracks.length;i++){names[i]=tracks[i].id==-1?"关闭":tracks[i].name;if(active==tracks[i].id)selected=i;}
        showDialog(new AlertDialog.Builder(this).setTitle(captions?"字幕":"音轨").setSingleChoiceItems(names,selected,(dialog,index)->{
            if(player!=null){if(captions)player.setSpuTrack(tracks[index].id);else player.setAudioTrack(tracks[index].id);}dialog.dismiss();
        }).setNegativeButton("取消",null));
    }
    private boolean nextEpisode(boolean automatic) {
        return stepEpisode(1,automatic);
    }
    private void onPlaybackEnded(){
        stopPlayback(true);
        if(externalPlayback){renderPlaybackState(false);setPlaybackNotice("外部视频播放结束",Notice.WARNING);return;}
        if(work==null||file==null)return;
        String kind=work.optString("kind");
        if((kind.equals("series")||kind.equals("fans"))&&!getSharedPreferences("player",0).getBoolean("auto_next",true)){showControls(true);return;}
        if(!nextEpisode(true)){
            if(queueMode&&getSharedPreferences("queue",0).getInt("repeat",0)==2)load(work.optLong("id"),0);
            else nextWork(true);
        }
    }
    private boolean stepEpisode(int direction,boolean automatic) {
        if(work==null||file==null)return false;
        JSONArray files=work.optJSONArray("files");
        if(files==null)return false;
        for(int i=0;i<files.length();i++)if(files.optJSONObject(i).optLong("id")==file.optLong("id")) {
            int next=i+direction;if(next<0||next>=files.length())break;
            long nextId=files.optJSONObject(next).optLong("id");load(work.optLong("id"),nextId);return true;
        }
        if(!automatic)Toast.makeText(this,direction<0?"已经是第一个视频":"已经是最后一个视频",Toast.LENGTH_SHORT).show();return false;
    }
    private void setNavigationPending(boolean value){
        navigationPending=value;
        if(viewingAction!=null)viewingAction.setEnabled(!value);
        if(previousVideo!=null)previousVideo.setEnabled(!value&&!externalPlayback);if(nextVideo!=null)nextVideo.setEnabled(!value&&!externalPlayback);if(quickFiles!=null)quickFiles.setEnabled(!value&&!externalPlayback);
        refreshGaze();
    }
    private void stepVideo(int direction){
        if(!requireLibrary("上下部切换"))return;
        if(navigationPending||work==null||file==null)return;
        if(stepEpisode(direction,true))return;
        if(queueMode){stepQueue(direction,false);return;}
        if(work.optString("kind").equals("series")){Toast.makeText(this,direction<0?"已经是第一集":"已经是最后一集",Toast.LENGTH_SHORT).show();return;}
        final long current=work.optLong("id"),currentFile=file==null?0:file.optLong("id");final int ticket=generation,hint=browsePosition;
        String supplied=getIntent().getStringExtra("browse_path");
        final String path=supplied!=null?supplied:"/api/works?kind="+Uri.encode(work.optString("kind"));
        setNavigationPending(true);setPlaybackNotice(direction<0?"正在查找上个视频…":"正在查找下个视频…",Notice.LOADING);
        network.execute(()->{try{
            VideoNavigator.Target target=VideoNavigator.adjacent(api,current,currentFile,direction,path,hint,()->Thread.currentThread().isInterrupted()||ticket!=generation);
            runOnUiThread(()->{if(isDestroyed()||ticket!=generation)return;setNavigationPending(false);
                if(target==null){setPlaybackNotice("当前列表没有更多视频",Notice.WARNING);Toast.makeText(this,direction<0?"已经是第一个视频":"已经是最后一个视频",Toast.LENGTH_SHORT).show();return;}
                browsePosition=target.position;load(target.id,target.fileId>0?target.fileId:direction<0?-1:0);
            });
        }catch(Exception error){runOnUiThread(()->{if(!isDestroyed()&&ticket==generation){setNavigationPending(false);setPlaybackNotice("切换失败："+error.getMessage(),Notice.WARNING);Toast.makeText(this,"无法读取相邻视频，请检查连接后重试",Toast.LENGTH_SHORT).show();}});}});
    }
    private void stepQueue(int direction,boolean automatic){
        if(!requireLibrary("手机播放队列"))return;
        try{
            android.content.SharedPreferences prefs=getSharedPreferences("queue",0);JSONArray ids=new JSONArray(prefs.getString("ids","[]"));int current=-1;
            for(int i=0;i<ids.length();i++)if(ids.optLong(i)==work.optLong("id")){current=i;break;}
            int next=current+direction;
            if(current>=0&&prefs.getInt("repeat",0)==1&&ids.length()>0)next=(next+ids.length())%ids.length();
            if(current<0||next<0||next>=ids.length()){if(automatic)finish();else Toast.makeText(this,direction<0?"已经是队列第一个视频":"本轮队列已结束",Toast.LENGTH_SHORT).show();return;}
            prefs.edit().putInt("index",next).apply();load(ids.getLong(next),direction<0?-1:0);
        }catch(Exception exception){error(exception);}
    }
    private void nextWork(boolean automatic) {
        if(!requireLibrary("媒体库连续播放"))return;
        if(!queueMode) {
            if(automatic)finish();else Toast.makeText(this,"请从媒体库菜单选择顺序或随机播放",Toast.LENGTH_SHORT).show();return;
        }
        stepQueue(1,automatic);
    }
    @Override protected void onStart(){super.onStart();started=true;if(controller!=null)controller.active(true);if(usesGlVideo()&&vrVideo!=null)vrVideo.onResume();if(externalPlayback){if(externalSource!=null)startPlayback();else loadExternalSource();}else if(api!=null){if(file!=null)startPlayback();else load(desiredWork,desiredFile);}}
    @Override protected void onPause(){
        playerForeground=false;refreshGaze();if(externalPlayback)externalResumed=false;cancelHoldSpeed();
        if(controller!=null){if(smallWindow())controller.clearHeld();else controller.active(false);}
        if(player!=null){if(!smallWindow())player.pause();tick(false,false);}
        super.onPause();
    }
    @Override protected void onResume(){super.onResume();playerForeground=true;if(externalPlayback){externalResumed=true;if(externalPlayWhenResumed&&player!=null){externalPlayWhenResumed=false;beginDecoderPlayback();}}if(controller!=null)controller.active(true);if(root!=null&&!smallWindow()){setPlayerImmersive(immersive);showControls(true);}}
    @Override protected void onStop(){if(filePicker!=null)filePicker.dismiss();pictureInPictureRequested=false;if(controller!=null)controller.active(false);flushPreferences();started=false;generation++;cancelFileLoad();if(externalPlayback){externalLoading=false;externalPlayWhenResumed=false;}setNavigationPending(false);stopPlayback(false);if(externalPlayback)closeExternalSource();if(usesGlVideo()&&vrVideo!=null)vrVideo.onPause();super.onStop();}
    @Override protected void onSaveInstanceState(Bundle state){if(externalPlayback)state.putLong("external_position",player==null?resumeMs:positionMs());super.onSaveInstanceState(state);}
    @Override protected void onDestroy(){cancelHoldSpeed();if(filePicker!=null)filePicker.dismiss();cancelFileLoad();if(externalPlayback){generation++;externalLoading=false;if(player!=null)stopPlayback(false);}if(externalPlayback)closeExternalSource();if(controller!=null)controller.release();if(previewRequests!=null)previewRequests.close();if(backdrop!=null)backdrop.clear();handler.removeCallbacksAndMessages(null);network.shutdown();if(vrVideo!=null)vrVideo.release();super.onDestroy();}
}
