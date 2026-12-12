package net.lumen.media;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.os.Bundle;
import android.text.InputType;
import android.util.LruCache;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public final class MainActivity extends androidx.activity.ComponentActivity {
    private static final int BG=MediaStyle.BG, BLUE=MediaStyle.ACCENT, MUTED=MediaStyle.MUTED;
    final android.os.Handler downloadUpdates=new android.os.Handler(android.os.Looper.getMainLooper());
    final ExecutorService network=Executors.newFixedThreadPool(4);
    private ShuffleRequest shuffleRequests;
    private final LruCache<String,Bitmap> pictures=new LruCache<String,Bitmap>(24*1024) {
        @Override protected int sizeOf(String key,Bitmap image){return image.getByteCount()/1024;}
    };
    final ImageRequests imageRequests=new ImageRequests(pictures);
    Api api;
    private LinearLayout root,content;
    private PosterGrid posters;
    private ScrollView detailScroll;
    private FansAuthorHost fansAuthor;
    private Bundle pendingFansState;
    String kind="",query="",tagFilter="",actorFilter="",yearMinFilter="",yearMaxFilter="",ratingMinFilter="",tagsAllFilter="",tagsAnyFilter="",tagsNotFilter="";
    private boolean actresses=false;
    boolean favorites=false,recommended=false,discovery=false,watchlistOnly=false,dislikedOnly=false;
    private String mainPage="home";
    private boolean mineLanding=false;
    private String utilityPage="",actorPhoto="",actorPhotoName="";
    private boolean creatingSmartList;
    private Api connectionReturn;
    private Api legacyOtherServer;
    private String otherFolderId = "", otherFolderTitle = "", otherOverviewQuery = "";
    private boolean otherAll, refreshOtherOnReturn;
    private int otherOverviewOffset, otherOverviewScroll;
    private android.view.ViewGroup peopleGrid;
    private static final String[] GLOBAL_SHUFFLE_KINDS={"","movie","series","vr","fans","other"};
    private int shuffleRequest;
    int offset=0,generation=0;
    long detailId=0,renderedDetailId=0;
    private boolean returned=false;
    private JSONObject detail;
    private static final String[] PERSONAL_FIELDS={"favorite","liked","disliked","watchlist","rating"};
    private Api personalClient;
    private long personalIntent,personalConfirmation;
    private final java.util.Map<Long,PersonalState> personalStates=new java.util.HashMap<>();
    private static final class PersonalState {
        final java.util.Map<String,Long> intents=new java.util.HashMap<>();
        final java.util.Map<String,PersonalValue> confirmed=new java.util.HashMap<>();
    }
    private static final class PersonalValue {
        final Object value;final long intent,confirmation;
        PersonalValue(Object value,long intent,long confirmation){this.value=value;this.intent=intent;this.confirmation=confirmation;}
    }
    private LinearLayout browseRoot;
    final java.util.Map<Long,JSONObject> browseRecords=new java.util.HashMap<>();
    String sortField="added",watchFilter="",savedList="";
    private boolean sortDescending=true;
    private static final String[] DISCOVERY_SORT_KEYS={"discovered","site_added","title","year","community_rating"};
    private static final String[] DISCOVERY_SORT_NAMES={"首次发现","网站收录时间","影片名称","上映 / 首播日期","来源评分"};
    String discoverySort="discovered";
    boolean discoveryDescending=true;
    boolean discoveryOnline=false,discoveryProvidersLoaded=false;
    String discoveryProvider="",discoverySearchTask="",discoverySearchState="",discoverySearchMessage="",discoverySearchErrors="";
    JSONArray discoveryProviders=new JSONArray(),discoveryResultIds;
    String discoveryResultTag="";
    private int discoverySubmission=0;
    final java.util.Map<Long,Integer> browsePositions=new java.util.HashMap<>();
    private final java.util.Map<String,Integer> detailSeasons=new java.util.HashMap<>();
    private final java.util.ArrayDeque<NavigationState> navigationHistory=new java.util.ArrayDeque<>();
    private ScrollView browseScroll;
    int restoreOffset=0,restoreScroll=0;
    boolean mediaLibrariesSupported;
    boolean builtinLibraryScopeSupported;
    private long savedListScope;
    long mediaLibraryId;String mediaLibraryName="";
    private TextView browseLoading,catalogCount;
    private LinearLayout continuePanel;
    DiscoveryCoordinator discoveryCoordinator;
    DiscoveryFilters discoveryNextSearchFilters;
    int discoveryGridIndex,discoveryGridScroll;
    boolean discoveryRestoreScroll;
    private androidx.activity.OnBackPressedCallback navigationBack;
    private static final class NavigationState {
        String kind,query,tag,actor,year,yearMin,yearMax,ratingMin,tagsAll,tagsAny,tagsNot,sort,watch,list,discoverySort,discoveryProvider,searchTask,searchState,searchMessage,searchErrors,resultIds,resultTag;
        boolean favorites,recommended,discovery,actresses,descending,discoveryDescending,discoveryOnline,watchlistOnly,dislikedOnly,nextSearchFilters;
        String mainPage,actorPhoto,actorPhotoName;
        long mediaLibraryId,savedListScope;String mediaLibraryName;
        int offset,scroll,detailScroll,gridIndex,gridScroll;
        JSONObject detail;
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        navigationBack=new androidx.activity.OnBackPressedCallback(true){@Override public void handleOnBackPressed(){
            if(detailId>0&&fansAuthor!=null&&fansAuthor.goUp())return;
            if(detailId>0)returnLibrary();else if(!utilityPage.isEmpty())returnUtility();else if(otherVideosBrowse()&&!otherFolderId.isEmpty())returnOtherOverview();else if(!navigationHistory.isEmpty())restoreNavigation();else if(!mainPage.equals("home"))navigatePrimary("home");else{setEnabled(false);try{getOnBackPressedDispatcher().onBackPressed();}finally{setEnabled(true);}}
        }};getOnBackPressedDispatcher().addCallback(navigationBack);
        sortField=getSharedPreferences("catalog",0).getString("sort","added");sortDescending=getSharedPreferences("catalog",0).getBoolean("descending",true);
        discoverySort=getSharedPreferences("discovery",0).getString("sort","discovered");discoveryDescending=getSharedPreferences("discovery",0).getBoolean("descending",true);
        if(!java.util.Arrays.asList(DISCOVERY_SORT_KEYS).contains(discoverySort))discoverySort="discovered";
        Connection connection=Connection.load(this);
        if(connection==null)showConnection();else {api=new Api(connection);mediaLibrariesSupported=getSharedPreferences("server_features",0).getBoolean(connection.base,false);builtinLibraryScopeSupported=getSharedPreferences("server_features",0).getBoolean("builtin:"+connection.base,false);refreshLibraryCapabilities();if(state!=null&&state.containsKey("browse"))restoreBrowseState(state.getBundle("browse"));else showLibrary();}
        if(api!=null&&state!=null&&api.connection.base.equals(state.getString("fansServer"))){
            Bundle author=state.getBundle("fansAuthor");
            if(author!=null&&author.getLong("workId")>0){pendingFansState=author;openDetail(author.getLong("workId"));}
        }
    }
    @Override protected void onStop() {if(discoveryCoordinator!=null)discoveryCoordinator.setActive(false);if(fansAuthor!=null)fansAuthor.setActive(false);if(shuffleRequests!=null)shuffleRequests.cancel();imageRequests.cancelPage();super.onStop();}
    @Override protected void onStart() {super.onStart();if(discoveryCoordinator!=null&&discovery&&detailId==0)discoveryCoordinator.setActive(true);if(fansAuthor!=null)fansAuthor.setActive(true);if(api!=null&&root!=null)imageRequests.restore(api,root);}
    @Override protected void onResume() {
        super.onResume();
        if(returned && api!=null) {
            Api client=api;network.execute(()->ProgressRecovery.flush(getApplicationContext(),client));
            if(detailId>0)openDetail(detailId);else if(continuePanel!=null)loadContinue();
            else if(refreshOtherOnReturn&&otherVideosBrowse()){
                refreshOtherOnReturn=false;
                restoreBrowseState(browseState());
            }
        }
        returned=true;
    }
    @Override public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        if(api!=null&&discovery&&detailId==0&&discoveryCoordinator!=null){
            // Compose handles configuration in place, preserving modal drafts and grid state.
            discoveryEdgeToEdge();discoveryCoordinator.publish();return;
        }
        if(api!=null) { try {if(detailId>0 && detail!=null)renderDetail(detail);else {Bundle state=browseState();restoreBrowseState(state);}} catch(Exception e){message(e.getMessage());} }
    }
    @Override protected void onSaveInstanceState(Bundle state) {
        if(fansAuthor!=null&&api!=null){
            Bundle author=fansAuthor.save();author.putLong("workId",fansAuthor.getAuthorId());
            state.putBundle("fansAuthor",author);state.putString("fansServer",api.connection.base);
        }
        state.putBundle("browse",browseState());super.onSaveInstanceState(state);
    }
    private Bundle browseState() {
        Bundle state=new Bundle();state.putLong("mediaLibraryId",mediaLibraryId);state.putString("mediaLibraryName",mediaLibraryName);state.putLong("savedListScope",savedListScope);
        String[] keys={"kind","query","tag","actor","yearMin","yearMax","ratingMin","tagsAll","tagsAny","tagsNot","sort","watch","list","discoverySort","provider","task","searchState","searchMessage","searchErrors","resultTag"};
        String[] values={kind,query,tagFilter,actorFilter,yearMinFilter,yearMaxFilter,ratingMinFilter,tagsAllFilter,tagsAnyFilter,tagsNotFilter,sortField,watchFilter,savedList,discoverySort,discoveryProvider,discoverySearchTask,discoverySearchState,discoverySearchMessage,discoverySearchErrors,discoveryResultTag};
        for(int i=0;i<keys.length;i++)state.putString(keys[i],values[i]);
        state.putString("utilityPage",utilityPage);state.putString("actorPhoto",actorPhoto);state.putString("actorPhotoName",actorPhotoName);state.putString("mainPage",mainPage);state.putBoolean("mineLanding",mineLanding);state.putBoolean("watchlistOnly",watchlistOnly);state.putBoolean("dislikedOnly",dislikedOnly);
        state.putBoolean("favorites",favorites);state.putBoolean("recommended",recommended);state.putBoolean("discovery",discovery);state.putBoolean("actresses",actresses);
        state.putBoolean("descending",sortDescending);state.putBoolean("discoveryDescending",discoveryDescending);state.putBoolean("online",discoveryOnline);
        state.putString("results",discoveryResultIds==null?null:discoveryResultIds.toString());state.putBoolean("nextSearchFilters",discoveryNextSearchFilters!=null);state.putInt("discoveryGridIndex",discoveryGridIndex);state.putInt("discoveryGridScroll",discoveryGridScroll);
        state.putInt("offset",Math.max(offset,restoreOffset));state.putInt("scroll",browseScroll==null?restoreScroll:browseScroll.getScrollY());
        state.putString("otherFolderId",otherFolderId);state.putString("otherFolderTitle",otherFolderTitle);
        state.putBoolean("otherAll",otherAll);state.putInt("otherOverviewOffset",otherOverviewOffset);state.putInt("otherOverviewScroll",otherOverviewScroll);state.putString("otherOverviewQuery",otherOverviewQuery);
        return state;
    }
    private void restoreBrowseState(Bundle state) {
        if(state==null){showLibrary();return;}
        mediaLibraryId=state.getLong("mediaLibraryId",0);mediaLibraryName=state.getString("mediaLibraryName","");savedListScope=state.getLong("savedListScope",0);
        otherFolderId=state.getString("otherFolderId","");otherFolderTitle=state.getString("otherFolderTitle","");
        otherAll=state.getBoolean("otherAll");otherOverviewOffset=state.getInt("otherOverviewOffset");otherOverviewScroll=state.getInt("otherOverviewScroll");otherOverviewQuery=state.getString("otherOverviewQuery","");
        kind=state.getString("kind","");query=state.getString("query","");tagFilter=state.getString("tag","");actorFilter=state.getString("actor","");
        yearMinFilter=state.getString("yearMin","");yearMaxFilter=state.getString("yearMax","");ratingMinFilter=state.getString("ratingMin","");tagsAllFilter=state.getString("tagsAll","");tagsAnyFilter=state.getString("tagsAny","");tagsNotFilter=state.getString("tagsNot","");
        sortField=state.getString("sort","added");watchFilter=state.getString("watch","");savedList=state.getString("list","");discoverySort=state.getString("discoverySort","discovered");
        discoveryProvider=state.getString("provider","");discoverySearchTask=state.getString("task","");discoverySearchState=state.getString("searchState","idle");discoverySearchMessage=state.getString("searchMessage","");discoverySearchErrors=state.getString("searchErrors","");discoveryResultTag=state.getString("resultTag","");
        mainPage=state.getString("mainPage","home");watchlistOnly=state.getBoolean("watchlistOnly");dislikedOnly=state.getBoolean("dislikedOnly");
        favorites=state.getBoolean("favorites");recommended=state.getBoolean("recommended");discovery=state.getBoolean("discovery");actresses=state.getBoolean("actresses");
        sortDescending=state.getBoolean("descending",true);discoveryDescending=state.getBoolean("discoveryDescending",true);discoveryOnline=state.getBoolean("online");
        try{String results=state.getString("results");discoveryResultIds=results==null?null:new JSONArray(results);}catch(Exception ignored){discoveryResultIds=null;}
        discoveryGridIndex=state.getInt("discoveryGridIndex",0);discoveryGridScroll=state.getInt("discoveryGridScroll",0);discoveryRestoreScroll=discovery;
        discoveryNextSearchFilters=state.getBoolean("nextSearchFilters")?discoveryFilterState():null;
        actorPhoto=state.getString("actorPhoto","");actorPhotoName=state.getString("actorPhotoName","");String utility=state.getString("utilityPage","");if(utility.equals("stats")){showStats();return;}if(utility.equals("lists")){smartLists();return;}if(utility.equals("connection")){showConnection();return;}
        if(state.getBoolean("mineLanding")){showMine();return;}
        showLibrary();restoreOffset=Math.max(1,state.getInt("offset"));restoreScroll=state.getInt("scroll");
    }
    @Override protected void onDestroy() {if(navigationBack!=null)navigationBack.remove();if(discoveryCoordinator!=null)discoveryCoordinator.dispose();disposeFansAuthor();if(shuffleRequests!=null)shuffleRequests.close();downloadUpdates.removeCallbacksAndMessages(null);imageRequests.close();network.shutdownNow();super.onDestroy();}
    private int dp(float value){return Math.round(value*getResources().getDisplayMetrics().density);}
    private TextView text(String value,int size,int color) {
        TextView view=new TextView(this);view.setText(value);view.setTextSize(size);if(size>=20)view.setTypeface(android.graphics.Typeface.DEFAULT,android.graphics.Typeface.BOLD);view.setTextColor(color);view.setFontFeatureSettings("kern");view.setPadding(0,dp(5),0,dp(5));return view;
    }
    private Button button(String title,Runnable action) {
        Button button=MediaStyle.action(this);button.setText(title);
        button.setOnClickListener(v->action.run());return button;
    }
    private AlertDialog showDialog(AlertDialog.Builder builder){
        AlertDialog dialog=builder.show();MediaStyle.dialogActions(dialog);return dialog;
    }
    private void base() {
        disposeFansAuthor();
        if(discoveryCoordinator!=null){discoveryCoordinator.setActive(false);if(detailId==0&&browseRoot==null){discoveryCoordinator.dispose();discoveryCoordinator=null;}}
        androidx.core.view.WindowCompat.setDecorFitsSystemWindows(getWindow(),true);
        getWindow().setStatusBarColor(MediaStyle.BG);getWindow().setNavigationBarColor(MediaStyle.BG);
        androidx.core.view.WindowInsetsControllerCompat bars=new androidx.core.view.WindowInsetsControllerCompat(getWindow(),getWindow().getDecorView());bars.setAppearanceLightStatusBars(false);bars.setAppearanceLightNavigationBars(false);
        imageRequests.cancelPage();
        root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setBackgroundColor(BG);root.setFitsSystemWindows(true);setContentView(root);
    }
    private void disposeFansAuthor(){
        if(fansAuthor!=null){fansAuthor.dispose();fansAuthor=null;}
    }
    void message(String value){if(!isDestroyed()){if(discovery&&detailId==0&&discoveryCoordinator!=null)discoveryCoordinator.message(value);else Toast.makeText(this,value,Toast.LENGTH_LONG).show();}}
    interface Work {JSONObject run() throws Exception;}
    interface Result {void accept(JSONObject result) throws Exception;}
    void request(Work work,Result result) {
        request(work,result,null);
    }
    void request(Work work,Result result,java.util.function.Consumer<String> failed) {
        final int ticket=generation;
        network.execute(()->{
            try {JSONObject value=work.run();runOnUiThread(()->{if(isDestroyed() || ticket!=generation)return;try{result.accept(value);}catch(Exception e){message(e.getMessage());}});}
            catch(Exception e){runOnUiThread(()->{if(!isDestroyed() && ticket==generation){if(failed!=null)failed.accept(e.getMessage());else message("连接失败："+e.getMessage());}});}
        });
    }
    private void showConnection() {
        if(shuffleRequests!=null)shuffleRequests.cancel();
        if(api!=null)connectionReturn=api;generation++;utilityPage="connection";mineLanding=false;detailId=0;api=null;navigationHistory.clear();discovery=false;discoveryProvidersLoaded=false;discoveryProviders=new JSONArray();clearDiscoverySearch();base();header("连接管理",connectionReturn!=null);
        LinearLayout panel=BiliMainUi.vertical(this);panel.setPadding(dp(16),dp(8),dp(16),dp(24));ScrollView connectionScroll=new ScrollView(this);connectionScroll.setFillViewport(true);connectionScroll.addView(panel);root.addView(connectionScroll,new LinearLayout.LayoutParams(-1,0,1));
        Connection saved=Connection.load(this);ConnectionLibraryRow current=new ConnectionLibraryRow(this,saved==null?"连接你的家庭媒体库":"当前保存的媒体库",saved==null?"":saved.base,R.drawable.design_system_connections,()->message("手机与电脑连接同一局域网后，填写电脑地址和访问密钥"));current.setTag("currentLibraryRow");panel.addView(BiliMainUi.groupCard(this,current));
        panel.addView(BiliMainUi.section(this,"服务器地址"));AutoCompleteTextView address=new SearchDropdown(this);address.setSingleLine(true);address.setHint("http://192.168.1.10:8097");address.setContentDescription("服务器地址");address.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);address.setText(getSharedPreferences("connection",0).getString("base",""));
        ArrayAdapter<ServerDiscovery.Server> servers=new ArrayAdapter<>(this,android.R.layout.simple_dropdown_item_1line);address.setAdapter(servers);address.setOnItemClickListener((parent,view,position,id)->address.setText(servers.getItem(position).address,false));panel.addView(SearchDropdown.row(address,getString(R.string.connection_dropdown_options)));
        panel.addView(BiliMainUi.section(this,"访问密钥"));EditText token=new EditText(this);token.setSingleLine(true);token.setHint("电脑端访问密钥");token.setContentDescription("访问密钥");token.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);if(saved!=null)token.setText(saved.token);MediaStyle.field(token);panel.addView(token,new LinearLayout.LayoutParams(-1,dp(48)));
        TextView status=text("",13,MUTED);panel.addView(status);
        Button connect=button("连接服务器",()->checkServer(address.getText().toString(),token.getText().toString(),status,true));
        MediaStyle.button(connect,true,false,false);panel.addView(connect,new LinearLayout.LayoutParams(-1,-2));
        Button check=button("检测连接",()->checkServer(address.getText().toString(),token.getText().toString(),status,false));
        BiliMainUi.lightAction(check,"check",false);panel.addView(check);
        TextView discoveryStatus=text("正在发现同一局域网内的服务端…",13,MUTED);Button discover=button("发现服务器",()->{});BiliMainUi.lightAction(discover,"server",false);panel.addView(discover);panel.addView(BiliMainUi.section(this,"已发现服务器"));panel.addView(discoveryStatus);LinearLayout found=BiliMainUi.group(this);panel.addView(BiliMainUi.groupCard(this,found));
        Runnable scan=()->{final int ticket=generation;discover.setEnabled(false);servers.clear();found.removeAllViews();discoveryStatus.setText("正在发现同一局域网内的服务端…");network.execute(()->{String failure="";try{ServerDiscovery.scan(server->runOnUiThread(()->{if(!isDestroyed()&&ticket==generation){servers.add(server);servers.notifyDataSetChanged();found.addView(new ConnectionLibraryRow(this,server.name,server.address,R.drawable.design_system_remote,()->{address.setText(server.address,false);discoveryStatus.setText("已选择 "+server.name);}));discoveryStatus.setText("发现 "+servers.getCount()+" 个服务端");}}));}catch(Exception error){failure="发现失败，可手动输入地址";}final String problem=failure;runOnUiThread(()->{if(!isDestroyed()&&ticket==generation){discover.setEnabled(true);discoveryStatus.setText(!problem.isEmpty()?problem:servers.isEmpty()?"未发现服务端。可重试或手动输入；请检查电脑服务和防火墙 UDP 8098。":"发现 "+servers.getCount()+" 个服务端，点击选择");}});});};discover.setOnClickListener(v->scan.run());scan.run();
        panel.addView(text("地址使用电脑的局域网 IPv4。电脑休眠或服务关闭时无法播放。",12,MUTED));panel.addView(BiliMainUi.settingsRow(this,"检查客户端更新","check",()->startActivity(new Intent(this,UpdateActivity.class))));
    }
    private void checkServer(String address,String token,TextView status,boolean save){
        try{
            Connection candidate=new Connection(address,token);
            Api client=new Api(candidate);
            status.setText("地址格式已验证，正在检查电脑服务和访问密钥…");
            request(client::checkConnection,info->{
                status.setText("地址可达，Lumen 服务和访问密钥已验证。");
                if(!save)return;
                try{candidate.save(this);}catch(Exception failure){status.setText("连接通过，但手机未能保存访问密钥。");return;}
                if(info.optBoolean("playback_recovery"))network.execute(()->ProgressRecovery.flush(getApplicationContext(),client));
                api=client;rememberLibraryCapabilities(client,info);connectionReturn=null;utilityPage="";
                pictures.evictAll();resetBrowseFilters();mainPage="home";showLibrary();
            },status::setText);
        }catch(Exception error){status.setText(error.getMessage());}
    }
    private void header(String title, boolean back) {
        LinearLayout row=MediaStyle.actionRow(this);row.setGravity(Gravity.CENTER_VERTICAL);row.setPadding(dp(16),dp(6),dp(16),dp(6));
        if(back||!navigationHistory.isEmpty()){Button previous=button("",this::onBackPressed);MediaStyle.quiet(previous,"back","返回上一页");row.addView(previous,new LinearLayout.LayoutParams(dp(48),dp(48)));}
        TextView brand=text(title,24,Color.WHITE);brand.setSingleLine(true);brand.setEllipsize(android.text.TextUtils.TruncateAt.END);brand.setMinHeight(dp(52));row.addView(brand,new LinearLayout.LayoutParams(0,-2,1));
        if(detailId>0&&detail!=null){
            Button more=button("",()->{});more.setTag("detailMore");MediaStyle.quiet(more,"more","当前影片操作");more.setOnClickListener(this::showDetailActions);row.addView(more,new LinearLayout.LayoutParams(dp(48),dp(48)));
        }else if(!utilityPage.equals("connection")){
            Button tasks=button("",mineLanding?this::showConnection:this::showTasks);MediaStyle.quiet(tasks,mineLanding?"server":"more",mineLanding?"连接管理":"电脑任务中心");row.addView(tasks,new LinearLayout.LayoutParams(dp(48),dp(48)));
        }
        root.addView(row);
    }
    private void showTasks(){if(api!=null)TaskCenter.show(this,api);}
    private void addToPhoneQueue(long workId){
        try{android.content.SharedPreferences prefs=getSharedPreferences("queue",0);JSONArray ids=new JSONArray(prefs.getString("ids","[]"));long currentScope=browseLibraryScope();long scope=ids.length()==0?currentScope:prefs.getLong("media_library_id",0);if(scope!=currentScope)scope=0;boolean found=false;for(int i=0;i<ids.length();i++)if(ids.optLong(i)==workId)found=true;if(!found)ids.put(workId);prefs.edit().putString("ids",ids.toString()).putLong("media_library_id",scope).apply();message("已加入手机播放队列");}catch(Exception error){message(error.getMessage());}
    }
    private void restartCurrent(long workId,long fileId){
        if(fileId<=0){message("没有可播放的视频");return;}
        request(()->api.post("/api/works/"+workId+"/watched",new JSONObject().put("state","unwatched").put("file_id",fileId)),result->{if(detailId==workId)startPlayer(fileId,false);});
    }
    private void showDetailActions(View anchor){
        if(detail==null)return;
        final JSONObject work=detail;final long workId=work.optLong("id"),fileId=work.optLong("resume_file_id");
        LinearLayout actions=MediaStyle.actionColumn(this);actions.setPadding(dp(16),dp(8),dp(16),dp(12));
        ScrollView scroll=new ScrollView(this);scroll.addView(actions);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("当前影片操作").setView(scroll).setNegativeButton("关闭",null).create();
        actions.addView(text("播放",16,MUTED));
        if(work.optString("kind").equals("fans")){
            Button resume=button("播放作者视频",()->{dialog.dismiss();startPlayer(fileId,false);});resume.setEnabled(fileId>0);actions.addView(resume);
            actions.addView(markButton(work,"favorite",false));actions.addView(markButton(work,"watchlist",false));
            actions.addView(button(work.isNull("rating")?"评分":work.optInt("rating")+" 分",()->{dialog.dismiss();showWorkRating(work);}));
            actions.addView(button(getString(R.string.mobile_detail_bookmarks),()->{dialog.dismiss();showFansBookmarks(work);}));
        }
        Button restart=button("从头播放",()->{dialog.dismiss();restartCurrent(workId,fileId);});restart.setEnabled(fileId>0);actions.addView(restart);
        Button remote=button("在电脑上播放",()->{dialog.dismiss();Intent intent=new Intent(this,RemoteActivity.class);intent.putExtra("work_id",workId);intent.putExtra("file_id",fileId);startActivity(intent);});remote.setEnabled(fileId>0);actions.addView(remote);
        actions.addView(button("加入手机播放队列",()->{addToPhoneQueue(workId);dialog.dismiss();}));
        actions.addView(text("观看记录",16,MUTED));actions.addView(button("修改观看状态",()->{dialog.dismiss();watchAction(workId,null);}));
        actions.addView(text("电脑端任务",16,MUTED));actions.addView(button("此影片的电脑任务",()->{dialog.dismiss();TaskCenter.show(this,api,workId);}));dialog.show();MediaStyle.sheet(dialog);
    }
    private void showWorkRating(JSONObject work){
        String[] scores={"清除评分","1 分","2 分","3 分","4 分","5 分","6 分","7 分","8 分","9 分","10 分"};
        showDialog(new AlertDialog.Builder(this).setTitle("我的评分").setSingleChoiceItems(scores,work.optInt("rating",0),(dialog,index)->{
            dialog.dismiss();personal("rating",index==0?JSONObject.NULL:index);
        }).setNegativeButton("取消",null));
    }
    private void showFansBookmarks(JSONObject work){
        LinearLayout entries=MediaStyle.actionColumn(this);entries.setPadding(dp(16),dp(8),dp(16),dp(12));
        ScrollView scroll=new ScrollView(this);scroll.addView(entries);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle(R.string.mobile_detail_bookmarks).setView(scroll).setNegativeButton("关闭",null).create();
        addDetailBookmarks(entries,work,dialog::dismiss);dialog.show();MediaStyle.sheet(dialog);
    }
    private void addDetailBookmarks(LinearLayout section,JSONObject work,Runnable beforePlay){
        JSONArray bookmarks=work.optJSONArray("bookmarks");
        if(bookmarks==null||bookmarks.length()==0){
            section.addView(DetailPresentation.empty(this,R.drawable.design_system_watchlist,getString(R.string.mobile_detail_no_bookmarks)));
            return;
        }
        LinearLayout entries=MediaStyle.actionColumn(this);entries.setTag("detailBookmarkActions");section.addView(entries);
        for(int i=0;i<bookmarks.length();i++){
            JSONObject mark=bookmarks.optJSONObject(i);if(mark==null)continue;
            LinearLayout entry=new LinearLayout(this);entry.setOrientation(LinearLayout.VERTICAL);entries.addView(entry);
            if(i<12&&!mark.isNull("image")){
                ImageView preview=new ImageView(this);preview.setScaleType(ImageView.ScaleType.FIT_CENTER);
                entry.addView(preview,new LinearLayout.LayoutParams(-1,dp(140)));loadImage(preview,mark.optString("image"));
            }
            entry.addView(button(String.format(java.util.Locale.ROOT,"%d:%02d · %s",mark.optInt("position")/60,mark.optInt("position")%60,mark.optString("title")),()->{
                beforePlay.run();Intent intent=playerIntent(mark.optLong("file_id"),false);
                intent.putExtra("start_position",mark.optDouble("position"));startActivity(intent);
            }));
            if(!mark.optString("note").isEmpty())entry.addView(text(mark.optString("note"),14,MUTED));
        }
    }
    private void resetBrowseFilters(){
        mediaLibraryId=0;mediaLibraryName="";savedListScope=0;
        otherFolderId="";otherFolderTitle="";otherOverviewQuery="";otherAll=false;refreshOtherOnReturn=false;
        otherOverviewOffset=0;otherOverviewScroll=0;
        kind="";query="";tagFilter="";actorFilter="";yearMinFilter="";yearMaxFilter="";ratingMinFilter="";tagsAllFilter="";tagsAnyFilter="";tagsNotFilter="";watchFilter="";savedList="";
        favorites=false;watchlistOnly=false;dislikedOnly=false;recommended=false;discovery=false;actresses=false;navigationHistory.clear();clearDiscoverySearch();
    }
    void navigatePrimary(String page){
        utilityPage="";resetBrowseFilters();mainPage=page;
        if(page.equals("mine")){showMine();return;}
        discovery=page.equals("discover");showLibrary();
    }
    private void bottomNavigation(){
        String active=mineLanding||!utilityPage.isEmpty()?"mine":discovery?"discover":favorites||watchlistOnly||!savedList.isEmpty()?"mine":!kind.isEmpty()||actresses?"library":mainPage;
        root.addView(NativeBottomNavigation.create(this,active,this::navigatePrimary),new LinearLayout.LayoutParams(-1,-2));
    }
    private void returnUtility(){
        if(utilityPage.equals("connection")&&connectionReturn!=null){api=connectionReturn;connectionReturn=null;}utilityPage="";if(api!=null)showMine();else finish();
    }
    private LinearLayout utility(String id,String title){
        generation++;utilityPage=id;mineLanding=false;mainPage="mine";detailId=0;renderedDetailId=0;browseRoot=null;continuePanel=null;detailScroll=null;browseLoading=null;base();header(title,true);
        ScrollView scroll=new ScrollView(this);LinearLayout page=BiliMainUi.vertical(this);page.setPadding(dp(16),dp(4),dp(16),dp(24));scroll.addView(page);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));browseScroll=scroll;bottomNavigation();return page;
    }
    private void showMine(){
        generation++;utilityPage="";mineLanding=true;mainPage="mine";detailId=0;renderedDetailId=0;browseRoot=null;continuePanel=null;detailScroll=null;browseLoading=null;base();header("我的",false);
        ScrollView scroll=new ScrollView(this);LinearLayout page=BiliMainUi.vertical(this);page.setTag("mineActions");page.setPadding(dp(16),0,dp(16),dp(24));scroll.addView(page);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));browseScroll=scroll;
        View profile=BiliMainUi.profile(this);page.addView(profile);String[] keys={"all","favorite","watchlist"};String[] paths={"/api/works?offset=0&limit=1","/api/works?offset=0&limit=1&favorite=true","/api/works?offset=0&limit=1&watchlist=true"};
        for(int i=0;i<keys.length;i++){final String key=keys[i],path=paths[i];TextView total=profile.findViewWithTag("mineTotal:"+key);request(()->api.get(path),reply->{total.setText(reply.has("total")?Integer.toString(reply.optInt("total")):"—");},error->{total.setText("—");total.setContentDescription("暂未取得数量，点击重新读取");total.setOnClickListener(v->showMine());});}
        page.addView(BiliMainUi.section(this,"我的影片"));
        Button favorite=button("收藏",()->openCollection(false)),wanted=button("想看",()->openCollection(true)),lists=button("智能片单",this::smartLists),stats=button("观影统计",this::showStats);
        Button[] shortcuts={favorite,wanted,lists,stats};String[] icons={"heart","bookmark","smart_playlist","statistics"};for(int i=0;i<shortcuts.length;i++)BiliMainUi.lightAction(shortcuts[i],icons[i],false);page.addView(BiliMainUi.quickGrid(this,shortcuts));
        LinearLayout devicesHeader=MediaStyle.row(this);devicesHeader.addView(BiliMainUi.section(this,"播放与设备"),new LinearLayout.LayoutParams(0,-2,1));devicesHeader.addView(globalShuffleButton());page.addView(devicesHeader);
        LinearLayout devices=BiliMainUi.group(this);devices.addView(BiliMainUi.settingsRow(this,"手机播放队列","phone_queue",this::queueEditor));devices.addView(BiliMainUi.settingsRow(this,"电脑遥控","remote",()->startActivity(new Intent(this,RemoteActivity.class))));devices.addView(BiliMainUi.settingsRow(this,"电脑任务中心","tasks",this::showTasks));page.addView(BiliMainUi.groupCard(this,devices));
        page.addView(BiliMainUi.section(this,"应用设置"));LinearLayout settings=BiliMainUi.group(this);settings.addView(BiliMainUi.settingsRow(this,"连接管理","server",this::showConnection));settings.addView(BiliMainUi.settingsRow(this,"检查客户端更新","check",()->startActivity(new Intent(this,UpdateActivity.class))));page.addView(BiliMainUi.groupCard(this,settings));bottomNavigation();
    }
    private String mineIcon(String label){
        switch(label){
            case "收藏":return "heart";
            case "想看":return "bookmark";
            case "智能片单":return "smart_playlist";
            case "观影统计":return "statistics";
            case "手机播放队列":return "phone_queue";
            case "电脑遥控":return "remote";
            case "电脑任务中心":return "tasks";
            case "连接管理":return "server";
            default:return "check";
        }
    }
    private void openCollection(boolean watchlist){resetBrowseFilters();mainPage="mine";watchlistOnly=watchlist;favorites=!watchlist;showLibrary();}
    long browseLibraryScope() {
        if (mediaLibraryId > 0) return mediaLibraryId;
        if (!savedList.isEmpty()) return savedListScope;
        return builtinLibraryScopeSupported && mainPage.equals("library") && !discovery && (!kind.isEmpty() || actresses)
                ? LibraryScope.BUILTIN : 0;
    }
    String mediaLibraryQuery(){return LibraryScope.query(browseLibraryScope(), "&");}
    private boolean rememberLibraryCapabilities(Api client, JSONObject info) {
        boolean named = info.optBoolean("media_libraries");
        boolean builtin = info.optBoolean("builtin_library_scope");
        boolean changed = mediaLibrariesSupported != named || builtinLibraryScopeSupported != builtin;
        mediaLibrariesSupported = named;
        builtinLibraryScopeSupported = builtin;
        String base = client.connection.base;
        getSharedPreferences("server_features",0).edit().putBoolean(base,named).putBoolean("builtin:"+base,builtin).apply();
        return changed;
    }
    private void refreshLibraryCapabilities(){
        Api client=api;network.execute(()->{try{JSONObject info=client.get("/api/info");if(info.optBoolean("playback_recovery"))ProgressRecovery.flush(getApplicationContext(),client);runOnUiThread(()->{if(isDestroyed()||api!=client)return;if(rememberLibraryCapabilities(client,info)&&detailId==0&&!mineLanding&&utilityPage.isEmpty()&&!discovery)showLibrary();});}catch(Exception ignored){}});
    }
    private void addMediaLibraries(){
        if(!mediaLibrariesSupported)return;
        LinearLayout container=new LinearLayout(this);root.addView(container,new LinearLayout.LayoutParams(-1,-2));
        request(()->api.get("/api/media-libraries"),reply->{
            JSONArray items=reply.optJSONArray("items");if(items==null||items.length()==0){if(mediaLibraryId>0){mediaLibraryId=0;mediaLibraryName="";showLibrary();}return;}
            boolean found=mediaLibraryId==0;for(int i=0;i<items.length();i++)if(items.optJSONObject(i)!=null&&items.optJSONObject(i).optLong("id")==mediaLibraryId)found=true;
            if(!found){resetBrowseFilters();mainPage="library";showLibrary();return;}
            container.addView(MediaLibrarySelector.create(this,items,mediaLibraryId,(id,name,type)->{resetBrowseFilters();mainPage="library";mediaLibraryId=id;mediaLibraryName=name;kind=type;showLibrary();},this::showLibrary),new LinearLayout.LayoutParams(-1,-2));
        },error->container.setVisibility(View.GONE));
    }
    private void browseCategories(){
        String[] labels={"全部","电影","剧集","VR","Fans","其他","女演员"},types={"","movie","series","vr","fans","other","actresses"};
        int selected=actresses?6:Math.max(0,java.util.Arrays.asList(types).indexOf(kind));
        View tabs=BiliMainUi.tabs(this,labels,selected,index->{String current=actresses?"actresses":kind;if(types[index].equals(current))return;resetBrowseFilters();mainPage="library";actresses=index==6;kind=actresses?"":types[index];showLibrary();});tabs.setTag("libraryCategory");tabs.setContentDescription("媒体分类，包含Fans与女演员");root.addView(tabs,new LinearLayout.LayoutParams(-1,-2));
    }
    private void showListActions(View anchor){
        PopupMenu menu=new PopupMenu(this,anchor);if(savedList.isEmpty())menu.getMenu().add("保存当前筛选为片单");menu.getMenu().add("顺序播放当前列表");menu.getMenu().add("随机播放当前列表");menu.getMenu().add("手机播放队列");if(posters!=null&&!otherVideosBrowse())menu.getMenu().add("恢复自动列数");
        menu.setOnMenuItemClickListener(item->{switch(item.getTitle().toString()){case "恢复自动列数":posters.autoColumns();break;case "保存当前筛选为片单":saveSmartList();break;case "顺序播放当前列表":if(api!=null)shuffleQueue(api,listPath(),browseLibraryScope(),false,true);break;case "随机播放当前列表":shuffle();break;default:queueEditor();}return true;});menu.show();
    }
    void showLibrary() {
        if(discovery){showDiscoveryPage();return;}
        generation++;catalogCount=null;mineLanding=false;browseRoot=null;continuePanel=null;detailId=0;renderedDetailId=0;detailScroll=null;browseLoading=null;offset=0;restoreOffset=0;restoreScroll=0;browsePositions.clear();browseRecords.clear();base();utilityPage="";if(!mainPage.equals("home"))header(actresses?"女演员":!actorFilter.isEmpty()?"演员作品":favorites?"收藏":watchlistOnly?"想看":!savedList.isEmpty()?savedList:mediaLibraryId>0?mediaLibraryName:"媒体库",false);
        boolean home=mainPage.equals("home")&&kind.isEmpty()&&!favorites&&!watchlistOnly&&!dislikedOnly&&!recommended&&!discovery&&!actresses&&query.isEmpty()&&tagFilter.isEmpty()&&actorFilter.isEmpty()&&yearMinFilter.isEmpty()&&yearMaxFilter.isEmpty()&&ratingMinFilter.isEmpty()&&tagsAllFilter.isEmpty()&&tagsAnyFilter.isEmpty()&&tagsNotFilter.isEmpty()&&watchFilter.isEmpty()&&savedList.isEmpty();
        LinearLayout searchRow=MediaStyle.row(this);searchRow.setGravity(Gravity.CENTER_VERTICAL);searchRow.setPadding(dp(16),0,dp(16),dp(8));if(mainPage.equals("home")){TextView brand=text("Lumen",22,BLUE);brand.setTypeface(android.graphics.Typeface.DEFAULT,android.graphics.Typeface.BOLD);searchRow.addView(brand);}
        EditText search=new EditText(this);search.setTextColor(Color.WHITE);search.setHintTextColor(MUTED);search.setHint(discovery?"按影片名称搜索":actresses?"搜索女演员":mainPage.equals("home")?getString(R.string.mobile_home_search):"搜索媒体库");search.setContentDescription(discovery?"发现影片名称搜索":actresses?"女演员搜索":"媒体库搜索");search.setSingleLine(true);search.setText(query);search.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        Runnable applySearch=()->{if(discovery&&discoveryOnline){startDiscoverySearch(search);return;}query=search.getText().toString().trim();showLibrary();};
        search.setOnEditorActionListener((view,action,event)->{if(action==EditorInfo.IME_ACTION_SEARCH){applySearch.run();return true;}return false;});
        android.graphics.drawable.StateListDrawable searchShape=new android.graphics.drawable.StateListDrawable();
        searchShape.addState(new int[]{android.R.attr.state_focused},MediaStyle.surface(this,MediaStyle.SURFACE,BLUE,12));
        searchShape.addState(new int[0],MediaStyle.surface(this,MediaStyle.SURFACE,net.lumen.media.ui.theme.NativeActionTokens.outlineVariant(true),12));
        search.setBackground(searchShape);
        search.setTextSize(14);
        search.setPadding(dp(12),0,dp(8),0);
        android.graphics.drawable.Drawable glass=getDrawable(R.drawable.design_system_search).mutate();glass.setTint(MUTED);glass.setBounds(0,0,dp(18),dp(18));search.setCompoundDrawables(glass,null,null,null);search.setCompoundDrawablePadding(dp(8));search.setContentDescription(actresses?"女演员搜索":"媒体库搜索");searchRow.addView(search,new LinearLayout.LayoutParams(0,dp(net.lumen.media.ui.theme.NativeActionTokens.inputHeightDp()),1));
        String activeTag=discovery&&discoveryOnline?discoveryResultTag:tagFilter;
        int count=(watchFilter.isEmpty()?0:1)+(savedList.isEmpty()?0:1)+(activeTag.isEmpty()?0:1)+(actorFilter.isEmpty()?0:1)+(yearMinFilter.isEmpty()?0:1)+(yearMaxFilter.isEmpty()?0:1)+(ratingMinFilter.isEmpty()?0:1)+(tagsAllFilter.isEmpty()?0:1)+(tagsAnyFilter.isEmpty()?0:1)+(tagsNotFilter.isEmpty()?0:1)+(favorites?1:0)+(watchlistOnly?1:0)+(dislikedOnly?1:0);
        Button filters=button("",this::showFilters);
        MediaStyle.quiet(filters,"filter","筛选媒体库"+(count>0?"，已选 "+count+" 项":""));
        searchRow.addView(filters,new LinearLayout.LayoutParams(dp(48),dp(48)));
        if(mainPage.equals("home")){
            Button homeMore=button("",()->{});
            homeMore.setTag("homeMore");
            MediaStyle.quiet(homeMore,"more",getString(R.string.mobile_home_more));
            homeMore.setOnClickListener(anchor->{
                PopupMenu menu=new PopupMenu(this,anchor);
                menu.getMenu().add(0,R.id.home_global_shuffle,0,R.string.global_shuffle_action);
                menu.setOnMenuItemClickListener(item->{showGlobalShuffle();return true;});
                menu.show();
            });
            searchRow.addView(homeMore,new LinearLayout.LayoutParams(dp(48),dp(48)));
        }
        root.addView(searchRow);
        if(mainPage.equals("home")){
            LinearLayout feed=MediaStyle.row(this);
            feed.setPadding(dp(16),0,dp(16),0);
            feed.addView(BiliMainUi.tabs(this,new String[]{"推荐","最近"},recommended?0:1,index->{
                boolean next=index==0;
                if(next==recommended)return;
                resetBrowseFilters();mainPage="home";recommended=next;showLibrary();
            }),new LinearLayout.LayoutParams(-1,-2));
            root.addView(feed);
        }
        if(!discovery&&!favorites&&!watchlistOnly&&savedList.isEmpty()&&actorFilter.isEmpty()){addMediaLibraries();if(!mainPage.equals("home")&&mediaLibraryId==0)browseCategories();}
        ScrollView scroll=new ScrollView(this);browseScroll=scroll;scroll.setOnScrollChangeListener((View.OnScrollChangeListener)(v,x,y,oldX,oldY)->imageRequests.prioritizeVisible());content=new LinearLayout(this);content.setOrientation(LinearLayout.VERTICAL);content.setPadding(dp(16),dp(8),dp(16),dp(16));scroll.addView(content);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        ChipLayout selectedFilters=MediaStyle.actionFlow(this);selectedFilters.setTag("activeFilters");selectedFilters.setPadding(0,dp(4),0,dp(8));
        if(!activeTag.isEmpty())selectedFilters.addView(filterChip(activeTag,()->{if(discovery&&discoveryOnline)discoveryResultTag="";else tagFilter="";showLibrary();}));
        if(!actorFilter.isEmpty())selectedFilters.addView(filterChip(actorFilter,()->{actorFilter="";showLibrary();}));
        if(!yearMinFilter.isEmpty()||!yearMaxFilter.isEmpty())selectedFilters.addView(filterChip("年份 "+yearMinFilter+"–"+yearMaxFilter,()->{yearMinFilter="";yearMaxFilter="";showLibrary();}));
        if(!ratingMinFilter.isEmpty())selectedFilters.addView(filterChip("评分 ≥ "+ratingMinFilter,()->{ratingMinFilter="";showLibrary();}));
        if(!tagsAllFilter.isEmpty())selectedFilters.addView(filterChip("标签:"+tagsAllFilter,()->{tagsAllFilter="";showLibrary();}));
        if(!tagsAnyFilter.isEmpty())selectedFilters.addView(filterChip("任一："+tagsAnyFilter,()->{tagsAnyFilter="";showLibrary();}));
        if(!tagsNotFilter.isEmpty())selectedFilters.addView(filterChip("排除："+tagsNotFilter,()->{tagsNotFilter="";showLibrary();}));
        if(!watchFilter.isEmpty())selectedFilters.addView(filterChip(watchFilter.equals("completed")?"已完成":watchFilter.equals("progress")?"观看中":"未开始",()->{watchFilter="";showLibrary();}));
        if(!savedList.isEmpty())selectedFilters.addView(filterChip("片单："+savedList,()->{savedList="";showLibrary();}));
        if(favorites)selectedFilters.addView(filterChip("已收藏",()->{favorites=false;showLibrary();}));
        if(watchlistOnly)selectedFilters.addView(filterChip("想看",()->{watchlistOnly=false;showLibrary();}));
        if(dislikedOnly)selectedFilters.addView(filterChip("不喜欢",()->{dislikedOnly=false;showLibrary();}));
        if(count>0)content.addView(selectedFilters);
        if(mainPage.equals("home")&&query.isEmpty()&&kind.isEmpty()){continuePanel=new LinearLayout(this);continuePanel.setOrientation(LinearLayout.VERTICAL);content.addView(continuePanel);loadContinue();}
        if(!actorFilter.isEmpty()){LinearLayout actorHeader=MediaStyle.row(this);actorHeader.setTag("actorIdentity");ImageView face=BiliMainUi.avatar(this,72);loadImage(face,actorFilter.equals(actorPhotoName)?actorPhoto:"");actorHeader.addView(face,new LinearLayout.LayoutParams(dp(72),dp(72)));LinearLayout identity=BiliMainUi.vertical(this);identity.addView(text(actorFilter,24,MediaStyle.TEXT));identity.addView(text("本地演员作品",13,MUTED));actorHeader.addView(identity,new LinearLayout.LayoutParams(0,-2,1));content.addView(actorHeader);}
        if(otherVideosBrowse()){showOtherVideos();return;}
        LinearLayout listHeading=MediaStyle.actionRow(this);listHeading.setGravity(Gravity.CENTER_VERTICAL);listHeading.setPadding(0,dp(16),0,dp(8));listHeading.setTag("listHeading");
        String title=recommended?"为我推荐":discovery?"影片发现":actresses?"女演员墙":favorites?"收藏":watchlistOnly?"想看":!savedList.isEmpty()?savedList:query.isEmpty()?(home?"最近入库":"媒体库"):"搜索结果";
        catalogCount=text(mainPage.equals("home")?title:actresses?"本地演员":"正在读取数量…",mainPage.equals("home")?19:14,MediaStyle.TEXT);catalogCount.setTag("catalogCount");listHeading.addView(catalogCount,new LinearLayout.LayoutParams(0,-2,1));
        if(!actresses){Button sort=button("排序 ↓",this::sorting);BiliMainUi.lightAction(sort,"sort",false);listHeading.addView(sort);Button listMore=button("",()->{});listMore.setContentDescription("当前列表操作");MediaStyle.quiet(listMore,"more","当前列表操作");listMore.setOnClickListener(this::showListActions);listHeading.addView(listMore,new LinearLayout.LayoutParams(dp(48),dp(48)));}content.addView(listHeading);
        posters=new PosterGrid(this);if(actresses){peopleGrid=BiliMainUi.actorGrid(this);content.addView(peopleGrid);}else content.addView(posters);bottomNavigation();
        if(actresses){loadActresses();return;}
        if(discovery&&discoveryOnline&&discoveryResultIds==null){content.addView(text(discoverySearchState.equals("running")||discoverySearchState.equals("queued")?"正在搜索站点，完成后显示本次结果。":"输入影片名称或标签，点击“搜索站点”。",15,MUTED));}else loadPage();
        if(discovery&&discoveryOnline&&!discoverySearchTask.isEmpty()&&(discoverySearchState.equals("running")||discoverySearchState.equals("queued")))pollDiscoverySearch(discoverySearchTask,generation);
    }
    private void discoveryEdgeToEdge(){
        androidx.activity.SystemBarStyle dark=androidx.activity.SystemBarStyle.dark(Color.TRANSPARENT);
        androidx.activity.EdgeToEdge.enable(this,dark,dark);
    }
    /** Only this destination is Compose; existing native pages keep their layout. */
    void showDiscoveryPage(){
        generation++;catalogCount=null;mineLanding=false;browseRoot=null;continuePanel=null;detailId=0;renderedDetailId=0;detailScroll=null;browseLoading=null;
        offset=0;restoreOffset=0;restoreScroll=0;browsePositions.clear();browseRecords.clear();browseScroll=null;content=null;
        if(!discoveryRestoreScroll){discoveryGridIndex=0;discoveryGridScroll=0;}base();
        root.setFitsSystemWindows(false);discoveryEdgeToEdge();
        discoveryCoordinator=new DiscoveryCoordinator(this);root.addView(discoveryCoordinator.getView(),new LinearLayout.LayoutParams(-1,-1));discoveryCoordinator.start();discoveryRestoreScroll=false;
        if(discoveryOnline&&!discoverySearchTask.isEmpty()&&discoverySearchBusy())pollDiscoverySearch(discoverySearchTask,generation);
    }
    DiscoveryFilters discoveryFilterState(){
        DiscoveryFilters initial=new DiscoveryFilters();initial.tag=discoveryOnline?discoveryResultTag:tagFilter;initial.searchTag=tagFilter;initial.hasResults=discoveryOnline&&discoveryResultIds!=null;initial.actor=actorFilter;initial.yearMin=yearMinFilter;initial.yearMax=yearMaxFilter;initial.ratingMin=ratingMinFilter;initial.tagsAll=tagsAllFilter;initial.tagsAny=tagsAnyFilter;initial.tagsNot=tagsNotFilter;initial.watch=watchFilter;initial.favorite=favorites;initial.wanted=watchlistOnly;initial.disliked=dislikedOnly;initial.online=discoveryOnline;initial.provider=discoveryProvider;return initial;
    }
    void applyDiscoveryFilters(DiscoveryFilters next,String queryText){

            boolean queryChanged=!queryText.trim().equals(query);boolean modeChanged=next.online!=discoveryOnline;boolean providerChanged=!next.provider.equals(discoveryProvider);boolean sourceTagChanged=!next.searchTag.equals(tagFilter);if(discoveryOnline&&next.online&&discoverySearchBusy()&&(queryChanged||providerChanged||sourceTagChanged)){message(getString(R.string.discovery_controller_busy_source_edit));return;}query=queryText.trim();if(modeChanged){if(!next.online)clearDiscoverySearch();else {discoveryOnline=true;discoveryResultIds=null;discoveryResultTag="";}}
            discoveryOnline=next.online;discoveryProvider=next.provider;if(discoveryOnline){tagFilter=next.searchTag;discoveryResultTag=next.tag;if(queryChanged||modeChanged||providerChanged||sourceTagChanged||discoveryResultIds==null)discoveryNextSearchFilters=next.copy();}else{tagFilter=next.tag;discoveryNextSearchFilters=null;}
            actorFilter=next.actor;yearMinFilter=next.yearMin;yearMaxFilter=next.yearMax;ratingMinFilter=next.ratingMin;tagsAllFilter=next.tagsAll;tagsAnyFilter=next.tagsAny;tagsNotFilter=next.tagsNot;watchFilter=next.watch;favorites=next.favorite;watchlistOnly=next.wanted;dislikedOnly=next.disliked;
            showLibrary();if(discoveryOnline&&(queryChanged||modeChanged||providerChanged||sourceTagChanged)&&(!query.isEmpty()||!tagFilter.isEmpty()))discoveryCoordinator.startSearchWhenReady();
    }
    private String continueTime(double seconds){
        long elapsed=(long)Math.max(0,seconds);
        if(elapsed>=3600)return String.format(java.util.Locale.ROOT,"%d:%02d:%02d",elapsed/3600,elapsed/60%60,elapsed%60);
        return String.format(java.util.Locale.ROOT,"%d:%02d",elapsed/60,elapsed%60);
    }
    private void loadContinue() {
        final LinearLayout panel=continuePanel;if(panel==null)return;
        request(()->api.get("/api/continue?limit=24"),result->{
            if(panel!=continuePanel)return;panel.removeAllViews();JSONArray items=result.optJSONArray("items");if(items==null||items.length()==0){panel.setVisibility(View.GONE);return;}panel.setVisibility(View.VISIBLE);
            panel.addView(BiliMainUi.section(this,"继续观看"));HorizontalScrollView scroll=BiliMainUi.resumeStrip(this);LinearLayout row=MediaStyle.row(this);scroll.addView(row);panel.addView(scroll);
            for(int i=0;i<items.length();i++){
                JSONObject work=items.getJSONObject(i),resume=work.optJSONObject("resume");if(resume==null)continue;long workId=work.optLong("id"),fileId=resume.optLong("file_id");
                LinearLayout card=MediaStyle.row(this);card.setGravity(Gravity.CENTER_VERTICAL);card.setPadding(dp(8),dp(8),dp(12),dp(8));card.setTag("continueCard:"+fileId);
                int cardWidth=dp(Math.min(384,Math.max(260,getResources().getConfiguration().screenWidthDp-32)));View surface=BiliMainUi.groupCard(this,card);row.addView(surface,new LinearLayout.LayoutParams(cardWidth,-2));
                FrameLayout artwork=new FrameLayout(this);artwork.setTag("continueArtwork:"+fileId);ImageView cover=new ImageView(this);MediaStyle.artwork(cover);artwork.setClipToOutline(true);artwork.setBackground(MediaStyle.surface(this,MediaStyle.BG,0,8));artwork.addView(cover,new FrameLayout.LayoutParams(-1,-1));card.addView(artwork,new LinearLayout.LayoutParams(dp(132),dp(92)));
                String thumbnail=resume.optString("thumbnail","");cover.setContentDescription("视频缩略图："+work.optString("title"));loadImage(cover,thumbnail);if(thumbnail.isEmpty()){TextView missing=text("暂无视频缩略图",11,MUTED);missing.setGravity(Gravity.CENTER);missing.setTag("continueThumbnailMissing:"+fileId);artwork.addView(missing,new FrameLayout.LayoutParams(-1,-1));}
                LinearLayout body=BiliMainUi.vertical(this);card.addView(body,new LinearLayout.LayoutParams(0,-2,1));TextView title=text(work.optString("title"),15,MediaStyle.TEXT);title.setMaxLines(2);title.setEllipsize(android.text.TextUtils.TruncateAt.END);LinearLayout titleRow=MediaStyle.row(this);titleRow.addView(title,new LinearLayout.LayoutParams(0,-2,1));body.addView(titleRow);
                String filename=resume.optString("name",resume.optString("file_name",resume.optString("label")));
                View.OnLongClickListener identify=view->{
                    showDialog(new AlertDialog.Builder(this).setTitle(work.optString("title")).setMessage(filename).setPositiveButton("关闭",null));
                    return true;
                };
                surface.setOnLongClickListener(identify);
                surface.setOnClickListener(view->openDetail(workId));
                surface.setFocusable(true);
                double duration=resume.optDouble("duration",0),position=resume.optDouble("position",0);
                String elapsed=continueTime(position);
                String resumeTime=duration>0?getString(R.string.mobile_home_resume_time,elapsed,continueTime(duration)):"已看 "+elapsed;
                TextView times=text(resumeTime,11,MUTED);
                times.setTag("continueTime:"+fileId);
                body.addView(times);
                if(duration>0){
                    LinearLayout.LayoutParams progressBounds=new LinearLayout.LayoutParams(-1,dp(4));
                    progressBounds.topMargin=dp(4);
                    body.addView(DetailPresentation.progress(this,position,duration),progressBounds);
                }
                PlaybackIconButton play=new PlaybackIconButton(this,"play",position>0?"继续播放":"播放下一集");play.setTag("continuePlay:"+fileId);play.setOnClickListener(view->{Intent intent=new Intent(this,PlayerActivity.class);intent.putExtra("work_id",workId);intent.putExtra("file_id",fileId);intent.putExtra("queue",false);startActivity(intent);});play.setContentDescription("续播："+work.optString("title")+" · "+resume.optString("label"));
                // Keep the playback target beside the image so it cannot cover its subject.
                titleRow.addView(play,new LinearLayout.LayoutParams(dp(48),dp(48)));
            }
        },error->{if(panel!=continuePanel)return;panel.removeAllViews();panel.setVisibility(View.VISIBLE);panel.addView(button("续播读取失败，点击重试",this::loadContinue));});
    }
    String listPath() {
        String path=recommended?"/api/recommendations?":discovery?"/api/discover?":"/api/works?";
        boolean onlineResult=discovery&&discoveryOnline;
        String ids="";if(onlineResult){java.util.ArrayList<String> selected=new java.util.ArrayList<>();if(discoveryResultIds!=null)for(int i=0;i<discoveryResultIds.length();i++)selected.add(Long.toString(discoveryResultIds.optLong(i)));ids="&ids="+android.text.TextUtils.join(",",selected);}
        return path+"offset="+offset+"&limit=30&kind="+kind+"&favorite="+favorites+"&watchlist="+watchlistOnly+(dislikedOnly?"&disliked=true":"")+"&q="+android.net.Uri.encode(onlineResult?"":query)+(discovery?"&tag_q=":"&tag=")+android.net.Uri.encode(onlineResult?discoveryResultTag:tagFilter)+"&actor="+android.net.Uri.encode(actorFilter)+"&year_min="+android.net.Uri.encode(yearMinFilter)+"&year_max="+android.net.Uri.encode(yearMaxFilter)+"&rating_min="+android.net.Uri.encode(ratingMinFilter)+"&tags_all="+android.net.Uri.encode(tagsAllFilter)+"&tags_any="+android.net.Uri.encode(tagsAnyFilter)+"&tags_not="+android.net.Uri.encode(tagsNotFilter)+"&sort="+(discovery?discoverySort:sortField)+"&direction="+((discovery?discoveryDescending:sortDescending)?"desc":"asc")+"&watch_state="+watchFilter+"&list="+android.net.Uri.encode(savedList)+ids+mediaLibraryQuery();
    }
    void saveDiscoverySort(){getSharedPreferences("discovery",0).edit().putString("sort",discoverySort).putBoolean("descending",discoveryDescending).apply();}
    void clearDiscoverySearch(){
        discoveryNextSearchFilters=null;discoverySubmission++;discoveryOnline=false;discoverySearchTask="";discoverySearchState="";discoverySearchMessage="";discoverySearchErrors="";discoveryResultIds=null;discoveryResultTag="";
    }
    boolean discoverySearchBusy(){return discoverySearchState.equals("queued")||discoverySearchState.equals("running");}
    void startDiscoverySearch(EditText search){
        if(discoverySearchBusy())return;
        if(search!=null)query=search.getText().toString().trim();
        if(query.isEmpty()&&tagFilter.isEmpty()){message(getString(R.string.discovery_controller_enter_query));return;}
        if(!discoveryProvidersLoaded||discoveryProviders.length()==0){message(getString(R.string.discovery_controller_choose_provider));return;}
        if(!tagFilter.isEmpty()&&!discoveryProvider.isEmpty())for(int i=0;i<discoveryProviders.length();i++){
            JSONObject provider=discoveryProviders.optJSONObject(i);
            if(provider!=null&&provider.optString("id").equals(discoveryProvider)&&!provider.optBoolean("supports_tags")){
                discoverySearchTask="";discoverySearchState="failed";discoveryResultIds=null;discoverySearchMessage=getString(R.string.discovery_controller_source_unsupported_tag);discoverySearchErrors="";showLibrary();return;
            }
        }
        // A new site search uses only its explicit name/tag/provider inputs;
        // old local-library conditions must not silently discard site matches.
        kind="";actorFilter="";yearMinFilter="";yearMaxFilter="";ratingMinFilter="";tagsAllFilter="";tagsAnyFilter="";tagsNotFilter="";favorites=false;watchlistOnly=false;dislikedOnly=false;watchFilter="";savedList="";discoveryResultTag="";
        // Only an explicitly applied sheet draft carries result conditions into a
        // new site task. Conditions left behind by other pages never do.
        if(discoveryNextSearchFilters!=null){DiscoveryFilters selected=discoveryNextSearchFilters;discoveryResultTag=selected.tag;actorFilter=selected.actor;yearMinFilter=selected.yearMin;yearMaxFilter=selected.yearMax;ratingMinFilter=selected.ratingMin;tagsAllFilter=selected.tagsAll;tagsAnyFilter=selected.tagsAny;tagsNotFilter=selected.tagsNot;watchFilter=selected.watch;favorites=selected.favorite;watchlistOnly=selected.wanted;dislikedOnly=selected.disliked;discoveryNextSearchFilters=null;}
        final JSONObject payload=new JSONObject();
        try{payload.put("query",query).put("tag",tagFilter).put("plugin",discoveryProvider);}catch(Exception error){message(error.getMessage());return;}
        savedList="";discoveryResultIds=null;discoverySearchTask="";discoverySearchState="queued";discoverySearchMessage=getString(R.string.discovery_controller_submitting);discoverySearchErrors="";showLibrary();
        final int submission=++discoverySubmission;final Api client=api;
        network.execute(()->{
            try{
                String task=client.post("/api/discovery/search",payload).getString("task_id");
                runOnUiThread(()->{if(isDestroyed()||submission!=discoverySubmission||api!=client)return;
                    discoverySearchTask=task;discoverySearchState="queued";discoverySearchMessage=getString(R.string.discovery_controller_queued);
                    if(discovery&&discoveryOnline&&detailId==0)showLibrary();
                });
            }catch(Exception error){runOnUiThread(()->{if(isDestroyed()||submission!=discoverySubmission||api!=client)return;
                discoverySearchState="failed";discoverySearchMessage=getString(R.string.discovery_controller_submit_failed);discoverySearchErrors=error.getMessage()==null?error.toString():error.getMessage();
                if(discovery&&discoveryOnline&&detailId==0)showLibrary();
            });}
        });
    }
    private void pollDiscoverySearch(String task,int ticket){
        if(isDestroyed()||ticket!=generation||!discovery||!discoveryOnline||!task.equals(discoverySearchTask))return;
        request(()->api.get("/api/discovery/search/"+task),state->{
            String phase=state.optString("status");JSONObject result=state.optJSONObject("result");
            if(phase.equals("done")||phase.equals("failed")||phase.equals("cancelled")){
                discoverySearchState=phase;discoverySearchErrors=discoveryErrors(result);
                if(phase.equals("done")){
                    discoveryResultIds=result==null?new JSONArray():result.optJSONArray("ids");if(discoveryResultIds==null)discoveryResultIds=new JSONArray();
                    discoverySearchMessage=getString(R.string.discovery_controller_search_done,discoveryResultIds.length());
                }else{
                    discoveryResultIds=null;discoverySearchMessage=phase.equals("cancelled")?getString(R.string.discovery_controller_cancelled):getString(R.string.discovery_controller_failed);
                    if(!state.isNull("error")&&!state.optString("error").isEmpty())discoverySearchErrors=state.optString("error")+(discoverySearchErrors.isEmpty()?"":"\n"+discoverySearchErrors);
                }
                showLibrary();return;
            }
            discoverySearchState=phase;discoverySearchMessage=phase.equals("queued")?getString(R.string.discovery_controller_waiting):getString(R.string.discovery_controller_running);
            if(discoveryCoordinator!=null)discoveryCoordinator.publish();
            downloadUpdates.postDelayed(()->pollDiscoverySearch(task,ticket),750);
        },error->{
            discoverySearchState="interrupted";discoverySearchMessage=getString(R.string.discovery_controller_poll_failed);discoverySearchErrors=error;showLibrary();
        });
    }
    private String discoveryErrors(JSONObject result){
        JSONArray errors=result==null?null:result.optJSONArray("errors");java.util.ArrayList<String> messages=new java.util.ArrayList<>();
        if(errors!=null)for(int i=0;i<errors.length();i++){
            JSONObject error=errors.optJSONObject(i);if(error!=null)messages.add(error.optString("name",error.optString("plugin"))+"："+error.optString("message"));
        }
        return android.text.TextUtils.join("\n",messages);
    }
    private Button filterChip(String text,Runnable remove){
        Button chip=button(text,remove);chip.setTextSize(13);chip.setMaxWidth(dp(230));chip.setMaxLines(1);chip.setEllipsize(android.text.TextUtils.TruncateAt.END);
        MediaStyle.button(chip,false,true,false);MediaStyle.icon(chip,"close",false);chip.setContentDescription("移除筛选："+text);return chip;
    }
    private AutoCompleteTextView filterInput(LinearLayout form,String label,String value){
        AutoCompleteTextView input=new SearchDropdown(this);input.setSingleLine(true);
        com.google.android.material.textview.MaterialTextView caption=new com.google.android.material.textview.MaterialTextView(input.getContext());caption.setText(label);caption.setTextAppearance(com.google.android.material.R.style.TextAppearance_Material3_LabelLarge);caption.setTextColor(net.lumen.media.ui.theme.NativeActionTokens.onSurfaceVariant(true));caption.setIncludeFontPadding(false);caption.setPadding(0,dp(8),0,dp(4));form.addView(caption);
        input.setHint(label.contains("演员")?R.string.search_dropdown_actor_hint:label.startsWith("年份")?R.string.search_dropdown_year_hint:label.contains("标签")?R.string.search_dropdown_tag_hint:R.string.search_dropdown_value_hint);input.setText(value);
        form.addView(SearchDropdown.row(input,getString(R.string.search_dropdown_options,label)));
        return input;
    }
    private void showFilters(){
        if(discovery){if(discoveryCoordinator!=null)discoveryCoordinator.onOpenFilters();return;}
        LinearLayout form=new LinearLayout(this);form.setOrientation(LinearLayout.VERTICAL);form.setTag("libraryFilterForm");form.setPadding(dp(16),0,dp(16),dp(12));
        final boolean[] onlyFavorites={favorites},onlyDisliked={dislikedOnly},onlyWanted={watchlistOnly};
        com.google.android.material.chip.Chip collection=LibraryFilterBottomSheet.choice(this,R.string.discovery_filter_favorite,"filterFavorite",favorites);
        com.google.android.material.chip.Chip wanted=LibraryFilterBottomSheet.choice(this,R.string.discovery_filter_wanted,"filterWanted",watchlistOnly);
        com.google.android.material.chip.Chip disliked=LibraryFilterBottomSheet.choice(this,R.string.discovery_filter_disliked,"filterDisliked",dislikedOnly);
        collection.setOnCheckedChangeListener((view,checked)->{onlyFavorites[0]=checked;if(checked)disliked.setChecked(false);});
        disliked.setOnCheckedChangeListener((view,checked)->{onlyDisliked[0]=checked;if(checked)collection.setChecked(false);});
        wanted.setOnCheckedChangeListener((view,checked)->onlyWanted[0]=checked);
        form.addView(LibraryFilterBottomSheet.section(this,R.string.discovery_filter_preferences));
        com.google.android.material.chip.ChipGroup preferences=LibraryFilterBottomSheet.choices(this,"filterPreferences");
        preferences.addView(collection);preferences.addView(wanted);preferences.addView(disliked);form.addView(preferences);
        AutoCompleteTextView tag=filterInput(form,getString(R.string.library_filter_tag),tagFilter),actor=filterInput(form,getString(R.string.discovery_filter_actor),actorFilter),multiTag=filterInput(form,getString(R.string.library_filter_tags_all),tagsAllFilter);
        AutoCompleteTextView anyTags=filterInput(form,getString(R.string.discovery_filter_tags_any),tagsAnyFilter),notTags=filterInput(form,getString(R.string.library_filter_tags_not),tagsNotFilter);
        AutoCompleteTextView yearFrom=filterInput(form,getString(R.string.discovery_filter_year_from),yearMinFilter),yearTo=filterInput(form,getString(R.string.discovery_filter_year_to),yearMaxFilter);
        yearFrom.setTag("filterYearFrom");yearTo.setTag("filterYearTo");
        yearFrom.setInputType(InputType.TYPE_CLASS_NUMBER);yearTo.setInputType(InputType.TYPE_CLASS_NUMBER);
        com.google.android.material.chip.ChipGroup tagSuggestions=LibraryFilterBottomSheet.choices(this,"filterTagSuggestions");int tagIndex=form.indexOfChild(SearchDropdown.container(tag));form.addView(tagSuggestions,tagIndex+1);
        AutoCompleteTextView rating=filterInput(form,getString(R.string.library_filter_rating),ratingMinFilter);rating.setInputType(InputType.TYPE_CLASS_NUMBER);
        java.util.ArrayList<String> scores=new java.util.ArrayList<>();for(int i=0;i<=10;i++)scores.add(Integer.toString(i));rating.setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_dropdown_item_1line,scores));
        String[] states={"","unwatched","progress","completed"};final int[] watching={Math.max(0,java.util.Arrays.asList(states).indexOf(watchFilter))};
        com.google.android.material.chip.ChipGroup watchRow=LibraryFilterBottomSheet.choices(this,"watchSegments");watchRow.setSingleSelection(true);watchRow.setSelectionRequired(true);
        int[] watchLabels={R.string.discovery_watch_all_short,R.string.discovery_watch_unwatched_short,R.string.discovery_filter_watch_progress,R.string.discovery_watch_completed_short};
        Runnable refreshWatch=()->{for(int i=0;i<watchRow.getChildCount();i++)((com.google.android.material.chip.Chip)watchRow.getChildAt(i)).setChecked(watching[0]==i);};
        for(int i=0;i<watchLabels.length;i++){final int index=i;com.google.android.material.chip.Chip option=LibraryFilterBottomSheet.choice(this,watchLabels[i],"filterWatch:"+states[i],watching[0]==i);option.setOnClickListener(view->watching[0]=index);watchRow.addView(option);}form.addView(watchRow,0);form.addView(LibraryFilterBottomSheet.section(this,R.string.discovery_filter_watch),0);
        LinearLayout yearPair=MediaStyle.row(this);yearPair.setOrientation(LinearLayout.HORIZONTAL);yearPair.setPadding(0,0,0,dp(8));
        for(AutoCompleteTextView input:new AutoCompleteTextView[]{yearFrom,yearTo}){View parent=SearchDropdown.container(input);int index=form.indexOfChild(parent);View label=form.getChildAt(index-1);form.removeView(label);form.removeView(parent);LinearLayout cell=new LinearLayout(this);cell.setOrientation(LinearLayout.VERTICAL);cell.addView(label);cell.addView(parent,new LinearLayout.LayoutParams(-1,-2));LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(0,-2,1);yearPair.addView(cell,lp);}form.addView(yearPair);
        LinearLayout advanced=new LinearLayout(this);advanced.setOrientation(LinearLayout.VERTICAL);advanced.setTag("advancedFilterFields");
        for(AutoCompleteTextView input:new AutoCompleteTextView[]{multiTag,anyTags,notTags,rating}){View parent=SearchDropdown.container(input);int index=form.indexOfChild(parent);View label=form.getChildAt(index-1);form.removeView(label);form.removeView(parent);advanced.addView(label);advanced.addView(parent);}
        advanced.setVisibility(tagsAllFilter.isEmpty()&&tagsAnyFilter.isEmpty()&&tagsNotFilter.isEmpty()&&ratingMinFilter.isEmpty()?View.GONE:View.VISIBLE);
        Button moreFilters=button(getString(R.string.library_filter_more),()->advanced.setVisibility(advanced.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE));BiliAuxiliaryUi.textAction(moreFilters,false);form.addView(moreFilters);form.addView(advanced);
        TextView status=BiliAuxiliaryUi.supporting(this,getString(R.string.library_filter_loading));status.setPadding(0,dp(8),0,dp(8));form.addView(status);
        LibraryFilterBottomSheet dialog=new LibraryFilterBottomSheet(this,form);dialog.setOnDismissListener(d->creatingSmartList=false);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view->{
            String from=yearFrom.getText().toString().trim(),to=yearTo.getText().toString().trim(),score=rating.getText().toString().trim();
            if(!from.isEmpty()&&(!from.matches("[0-9]{4}")||Integer.parseInt(from)<1800||Integer.parseInt(from)>2200)){yearFrom.setError(getString(R.string.discovery_filter_error_year));return;}
            if(!to.isEmpty()&&(!to.matches("[0-9]{4}")||Integer.parseInt(to)<1800||Integer.parseInt(to)>2200)){yearTo.setError(getString(R.string.discovery_filter_error_year));return;}
            if(!score.isEmpty()&&(!score.matches("[0-9]{1,2}")||Integer.parseInt(score)>10)){rating.setError(getString(R.string.discovery_filter_error_rating));return;}
            if(!from.isEmpty()&&!to.isEmpty()&&Integer.parseInt(from)>Integer.parseInt(to)){yearFrom.setError(getString(R.string.discovery_filter_error_range));return;}
            tagFilter=tag.getText().toString().trim();actorFilter=actor.getText().toString().trim();tagsAllFilter=multiTag.getText().toString().trim();tagsAnyFilter=anyTags.getText().toString().trim();tagsNotFilter=notTags.getText().toString().trim();
            yearMinFilter=from;yearMaxFilter=to;ratingMinFilter=score;favorites=onlyFavorites[0];dislikedOnly=onlyDisliked[0];watchlistOnly=onlyWanted[0];watchFilter=states[watching[0]];boolean createList=creatingSmartList;creatingSmartList=false;dialog.dismiss();showLibrary();if(createList)saveSmartList();
        });
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(view->{
            tag.setText("");actor.setText("");multiTag.setText("");anyTags.setText("");notTags.setText("");yearFrom.setText("");yearTo.setText("");rating.setText("");watching[0]=0;refreshWatch.run();wanted.setChecked(false);collection.setChecked(false);disliked.setChecked(false);
        });
        dialog.show();
        request(()->api.get("/api/filters?kind="+android.net.Uri.encode(kind)+"&discover="+discovery+mediaLibraryQuery()),options->{
            if(!dialog.isShowing())return;
            JSONArray suggested=options.optJSONArray("tags");if(suggested!=null)for(int i=0;i<Math.min(6,suggested.length());i++){String value=suggested.optString(i);tagSuggestions.addView(BiliMainUi.suggestionChip(this,value,()->tag.setText(value)));}
            AutoCompleteTextView[] inputs={tag,actor,multiTag,yearFrom,yearTo,anyTags,notTags};String[] keys={"tags","actors","tags","years","years","tags","tags"};
            for(int i=0;i<inputs.length;i++){
                JSONArray values=options.getJSONArray(keys[i]);java.util.ArrayList<String> choices=new java.util.ArrayList<>();
                for(int j=0;j<values.length();j++)choices.add(values.optString(j));
                inputs[i].setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_dropdown_item_1line,choices));
            }
            status.setText(R.string.library_filter_note);
        });
    }
    private boolean otherVideosBrowse(){
        return api!=null && api!=legacyOtherServer && mainPage.equals("library") && kind.equals("other") && !discovery;
    }

    private void showOtherVideos(){
        LinearLayout controls=MediaStyle.row(this);
        Button folders=button("文件夹",()->{
            if(!otherFolderId.isEmpty())returnOtherOverview();
            else if(otherAll){otherAll=false;showLibrary();}
        });
        BiliMainUi.lightAction(folders,"folder",!otherAll);
        controls.addView(folders);
        Button all=button("全部视频",()->{
            if(otherAll)return;
            otherAll=true;otherFolderId="";otherFolderTitle="";showLibrary();
        });
        BiliMainUi.lightAction(all,"video",otherAll);
        controls.addView(all);
        if(otherAll){
            controls.addView(new View(this),new LinearLayout.LayoutParams(0,1,1));
            Button more=button("",()->{});
            MediaStyle.quiet(more,"more","当前列表操作");
            more.setOnClickListener(this::showListActions);
            controls.addView(more,new LinearLayout.LayoutParams(dp(48),dp(48)));
        }
        content.addView(controls);
        if(!otherFolderId.isEmpty()){
            Button back=button("返回文件夹总览",this::returnOtherOverview);
            BiliMainUi.lightAction(back,"back",false);
            content.addView(back);
        }
        String heading=otherAll?"全部视频":otherFolderId.isEmpty()?"文件夹总览":otherFolderTitle;
        catalogCount=BiliMainUi.section(this,heading);
        catalogCount.setTag("otherVideoCount");
        content.addView(catalogCount);
        bottomNavigation();
        loadOtherVideos();
    }

    private void openOtherFolder(JSONObject folder){
        otherOverviewOffset=offset;
        otherOverviewScroll=browseScroll.getScrollY();
        otherOverviewQuery=query;
        otherFolderId=folder.optString("id");
        otherFolderTitle=folder.optString("name");
        showLibrary();
    }

    private void returnOtherOverview(){
        otherFolderId="";otherFolderTitle="";otherAll=false;query=otherOverviewQuery;
        showLibrary();
        restoreOffset=Math.max(1,otherOverviewOffset);
        restoreScroll=otherOverviewScroll;
    }

    private String otherVideoPath(boolean all,String folder){
        String path=listPath();
        String filters=path.substring(path.indexOf('?')+1).replaceFirst("^offset=[0-9]+&limit=30&","");
        return "/api/other-videos?mode="+(all?"all":"folders")+(folder.isEmpty()?"":"&folder="+android.net.Uri.encode(folder))+"&"+filters;
    }

    private void playOtherVideo(JSONObject video,String folder,boolean all,int index){
        long work=video.optLong("work_id"),file=video.optLong("file_id");
        if(work<=0||file<=0)return;
        Intent intent=playerIntent(work,file,false,browseLibraryScope());
        intent.putExtra("browse_path",otherVideoPath(all,folder));
        intent.putExtra("browse_position",index);
        refreshOtherOnReturn=true;
        startActivity(intent);
    }

    private void loadOtherVideos(){
        TextView loading=text("正在读取视频…",14,MUTED);
        browseLoading=loading;content.addView(loading);
        Api client=api;
        int start=offset;
        String path=otherVideoPath(otherAll,otherFolderId)+"&offset="+start+"&limit=24";
        request(()->{
            try{return client.get(path);}
            catch(Api.StatusException error){
                if(error.status==404||error.status==501)return new JSONObject().put("legacy",true);
                throw error;
            }
        }, result->{
            content.removeView(loading);browseLoading=null;
            if(result.optBoolean("legacy")){legacyOtherServer=client;showLibrary();return;}
            JSONArray items=result.getJSONArray("items");
            int total=result.optInt("total");
            boolean overview=result.optString("mode").equals("folders");
            JSONObject folder=result.optJSONObject("folder");
            if(folder!=null)otherFolderTitle=folder.optString("name",otherFolderTitle);
            String heading=overview?"文件夹总览":otherAll?"全部视频":otherFolderTitle;
            catalogCount.setText(heading+" · "+total+(overview?" 个文件夹":" 个视频"));
            if(total==0)content.addView(DetailPresentation.empty(this,R.drawable.design_system_library,getString(R.string.mobile_library_empty)));
            OtherVideoRows.OpenVideo details=(video,index)->openDetail(video.optLong("work_id"));
            for(int i=0;i<items.length();i++){
                JSONObject item=items.getJSONObject(i);
                View row=overview
                        ? OtherVideoRows.folder(this,item,()->openOtherFolder(item),
                            (video,index)->playOtherVideo(video,item.optString("id"),false,-1),details,this::loadImage)
                        : OtherVideoRows.video(this,item,start+i,otherAll,
                            (video,index)->playOtherVideo(video,otherFolderId,otherAll,index),details,this::loadImage);
                LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(-1,-2);
                params.bottomMargin=dp(8);
                content.addView(row,params);
            }
            offset=start+items.length();
            if(offset<restoreOffset&&offset<total&&items.length()>0){loadOtherVideos();return;}
            if(restoreOffset>0){
                restoreOffset=0;
                int position=restoreScroll;ScrollView target=browseScroll;
                target.post(()->target.scrollTo(0,position));
            }
            if(offset<total&&items.length()>0){
                Button more=button("加载更多 · "+offset+" / "+total,()->{});
                more.setOnClickListener(view->{content.removeView(more);loadOtherVideos();});
                content.addView(more);
            }
        }, error->{
            content.removeView(loading);browseLoading=null;
            Button retry=button("读取失败，点击重试",()->{});
            retry.setContentDescription("读取失败："+error+"。点击重试");
            retry.setOnClickListener(view->{content.removeView(retry);loadOtherVideos();});
            content.addView(retry);
        });
    }

    private void loadPage() {
        if(discovery){if(discoveryCoordinator!=null)discoveryCoordinator.loadPage();return;}
        if(otherVideosBrowse()){loadOtherVideos();return;}
        TextView loading=text("正在读取媒体库…",14,MUTED);browseLoading=loading;content.addView(loading);String path=listPath();
        request(()->api.get(path),result->{
            content.removeView(loading);if(browseLoading==loading)browseLoading=null;JSONArray items=result.getJSONArray("items");int total=result.optInt("total");if(catalogCount!=null)catalogCount.setText(mainPage.equals("home")?(recommended?"为我推荐":"最近入库"):"共 "+total+" 部");
            if(total==0)content.addView(DetailPresentation.empty(this,R.drawable.design_system_library,getString(R.string.mobile_library_empty)));
            int columns=Math.max(2,getResources().getConfiguration().screenWidthDp/165);
            int width=(getResources().getDisplayMetrics().widthPixels-dp(32))/columns;
            width=(getResources().getDisplayMetrics().widthPixels-dp(32)-(columns-1)*dp(6))/columns;
            for(int i=0;i<items.length();i++) {
                JSONObject work=items.getJSONObject(i);long id=work.getLong("id");browseRecords.put(id,work);browsePositions.put(id,offset+i);
                LinearLayout card=new LinearLayout(this);card.setTag("card:"+id);card.setOrientation(LinearLayout.VERTICAL);card.setPadding(0,dp(4),0,dp(10));
                FrameLayout cover=new FrameLayout(this);cover.setBackground(MediaStyle.surface(this,MediaStyle.SURFACE,0,12));cover.setClipToOutline(true);
                boolean cinema=work.optString("kind").equals("movie")||work.optString("kind").equals("vr");
                ImageView poster=cinema?new CatalogPoster(work.optString("title")):BiliMainUi.roundedPoster(this);MediaStyle.artwork(poster);poster.setBackgroundColor(Color.TRANSPARENT);if(cinema||(mainPage.equals("home")&&!recommended))poster.setScaleType(ImageView.ScaleType.CENTER_CROP);cover.addView(poster,new FrameLayout.LayoutParams(-1,-1));
                Button favorite=markButton(work,"favorite",true);FrameLayout.LayoutParams badge=new FrameLayout.LayoutParams(dp(48),dp(48),Gravity.TOP|Gravity.RIGHT);badge.setMargins(0,dp(6),dp(6),0);cover.addView(favorite,badge);
                card.addView(cover,new LinearLayout.LayoutParams(-1,(int)((width-dp(6))*1.5)));loadImage(poster,work.optString("cover",""));
                TextView title=text(work.optString("title"),14,MediaStyle.TEXT);
                title.setMaxLines(1);
                title.setPadding(0,dp(8),0,0);
                title.setEllipsize(android.text.TextUtils.TruncateAt.END);
                card.addView(title);
                String release=MediaDates.label(work);
                String score=work.isNull("community_rating")?"":String.format(java.util.Locale.ROOT,"★ %.1f",work.optDouble("community_rating"));
                String details=release.isEmpty()?score:score.isEmpty()?release:release+" · "+score;
                if(!details.isEmpty()){
                    TextView meta=text(details,12,MUTED);
                    meta.setMaxLines(1);
                    meta.setEllipsize(android.text.TextUtils.TruncateAt.END);
                    card.addView(meta);
                }
                android.util.TypedValue ripple=new android.util.TypedValue();
                if(getTheme().resolveAttribute(android.R.attr.selectableItemBackground,ripple,true)&&ripple.resourceId!=0)
                    card.setForeground(androidx.appcompat.content.res.AppCompatResources.getDrawable(this,ripple.resourceId));
                card.setFocusable(true);
                card.setOnClickListener(view->openDetail(id));
                JSONArray reasons=work.optJSONArray("reasons");
                if(recommended&&reasons!=null&&reasons.length()>0){
                    TextView reason=text(reasons.optString(0),11,MUTED);
                    reason.setMaxLines(1);reason.setEllipsize(android.text.TextUtils.TruncateAt.END);card.addView(reason);
                }
                card.setOnLongClickListener(view->{
                    PopupMenu menu=new PopupMenu(this,view);
                    menu.getMenu().add("查看详情").setOnMenuItemClickListener(item->{openDetail(id);return true;});
                    if(work.optInt("file_count")>0){
                        menu.getMenu().add("继续播放").setOnMenuItemClickListener(item->{
                            startActivity(new Intent(this,PlayerActivity.class).putExtra("work_id",id).putExtra("queue",false));return true;});
                        menu.getMenu().add("加入手机播放队列").setOnMenuItemClickListener(item->{addToPhoneQueue(id);return true;});
                    }
                    menu.show();return true;
                });
                posters.addView(card,new android.view.ViewGroup.LayoutParams(width,-2));
            }
            offset+=items.length();
            if(offset<restoreOffset&&offset<total&&items.length()>0){loadPage();return;}
            if(restoreOffset>0){restoreOffset=0;final int position=restoreScroll;ScrollView target=browseScroll;target.post(()->target.scrollTo(0,position));}
            if(offset<total) {Button more=button("加载更多  ·  "+offset+" / "+total,()->{});more.setOnClickListener(v->{content.removeView(more);loadPage();});content.addView(more);}
        },error->{
            content.removeView(loading);if(browseLoading==loading)browseLoading=null;
            TextView failure=text("读取失败："+error,14,MUTED);content.addView(failure);
            Button retry=button("重试读取媒体库",()->{});
            retry.setOnClickListener(view->{content.removeView(failure);content.removeView(retry);loadPage();});
            content.addView(retry);
        });
    }
    private void loadActresses() {
        TextView loading=text("正在读取女演员墙…",14,MUTED);browseLoading=loading;content.addView(loading);
        String path="/api/actresses?minimum=0&sort=average"+mediaLibraryQuery()+(query.isEmpty()?"":"&q="+android.net.Uri.encode(query));
        request(()->api.get(path),result->{
            content.removeView(loading);if(browseLoading==loading)browseLoading=null;
            JSONArray items=result.getJSONArray("items");
            if(items.length()==0)content.addView(text("还没有女演员资料。影片刮削演员后，这里会按出演数量与评分汇总。",16,MUTED));
            if(catalogCount!=null)catalogCount.setText("本地演员 · 共 "+items.length()+" 位");
            for(int i=0;i<items.length();i++){
                JSONObject actor=items.getJSONObject(i);LinearLayout card=BiliMainUi.vertical(this);card.setGravity(Gravity.CENTER_HORIZONTAL);card.setTag("actor:"+actor.optString("name"));ImageView photo=BiliMainUi.avatar(this,96);card.addView(photo,new LinearLayout.LayoutParams(dp(96),dp(96)));loadImage(photo,actor.optString("photo",""));
                TextView name=text(actor.optString("name"),15,MediaStyle.TEXT);name.setMaxLines(1);name.setEllipsize(android.text.TextUtils.TruncateAt.END);name.setGravity(Gravity.CENTER);card.addView(name,new LinearLayout.LayoutParams(-1,-2));TextView number=text(actor.optInt("count")+" 部作品",12,MUTED);number.setGravity(Gravity.CENTER);card.addView(number,new LinearLayout.LayoutParams(-1,-2));
                String average=actor.isNull("average")?"暂无评分":"均分 "+String.format(java.util.Locale.ROOT,"%.1f",actor.optDouble("average"));TextView rating=text(average+" · 已评分 "+actor.optInt("rated"),10,MUTED);rating.setGravity(Gravity.CENTER);card.addView(rating);
                card.setOnClickListener(view->{actorFilter=actor.optString("name");actorPhoto=actor.optString("photo");actorPhotoName=actor.optString("name");actresses=false;kind="movie";savedList="";query="";navigationHistory.clear();showLibrary();});peopleGrid.addView(card);
            }
        });
    }
    private void loadImage(ImageView view,String path) {
        if(view.getBackground()==null)view.setBackground(new MediaStyle.ArtworkPlaceholder());
        if(api!=null)imageRequests.load(api,view,path);
    }
    /** Movie/VR cards keep poster geometry while the existing image loader reports availability. */
    private final class CatalogPoster extends com.google.android.material.imageview.ShapeableImageView implements ImageRequests.TargetState {
        private final String title;
        CatalogPoster(String title){
            super(BiliMainUi.material(MainActivity.this));
            setShapeAppearanceModel(BiliMainUi.posterShape(MainActivity.this));
            this.title=title;
            onImageLoading();
        }
        @Override public void onImageLoading(){setImageDrawable(new MediaStyle.ArtworkPlaceholder());setContentDescription(getString(R.string.catalog_poster_loading,title));}
        @Override public void onImageLoaded(){setContentDescription(getString(R.string.catalog_poster_description,title));}
        @Override public void onImageFailed(){setImageDrawable(new MediaStyle.ArtworkPlaceholder());setContentDescription(getString(R.string.catalog_poster_unavailable,title));}
    }
    void openDetail(long id) {
        if(detailId==0){browseRoot=root;if(discoveryCoordinator!=null)discoveryCoordinator.setActive(false);}
        generation++;detailId=id;
        Api client=api;long version=personalReadVersion(client);
        long scope=browseLibraryScope();
        request(()->client.get("/api/works/"+id+LibraryScope.query(scope,"?")),work->{mergePersonalRead(client,id,version,work);renderDetail(work);});
    }
    private void renderDetail(JSONObject work) throws Exception {
        int previousScroll=renderedDetailId==work.optLong("id")&&detailScroll!=null?detailScroll.getScrollY():0;
        detail=work;detailId=work.getLong("id");renderedDetailId=detailId;
        Bundle restored=pendingFansState;pendingFansState=null;
        if(work.optString("kind").equals("fans")){
            detailScroll=null;
            if(fansAuthor!=null&&fansAuthor.getAuthorId()==detailId){fansAuthor.update(work);return;}
            base();header("Fans",true);
            long authorId=detailId,scope=browseLibraryScope();
            if(restored!=null&&restored.getLong("workId")!=authorId)restored=null;
            fansAuthor=new FansAuthorHost(this,api,imageRequests,work,restored,
                fileId->startActivity(playerIntent(authorId,fileId,false,scope)),fileId->watchAction(authorId,fileId));
            root.addView(fansAuthor.getView(),new LinearLayout.LayoutParams(-1,0,1));
            return;
        }
        base();
        ScrollView scroll=new ScrollView(this);
        scroll.setVerticalScrollBarEnabled(false);
        LinearLayout page=BiliMainUi.vertical(this);
        page.setPadding(0,0,0,dp(24));
        scroll.addView(page);
        root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        detailScroll=scroll;scroll.post(()->scroll.scrollTo(0,previousScroll));

        FrameLayout hero=new FrameLayout(this);
        DetailPresentation.Backdrop backdrop=new DetailPresentation.Backdrop(this);
        hero.addView(backdrop,new FrameLayout.LayoutParams(-1,-1));
        String coverPath=work.isNull("cover")?"":work.optString("cover");
        String thumbnailPath=work.isNull("thumbnail")?"":work.optString("thumbnail");
        JSONArray artwork=new JSONArray();
        if(!coverPath.isEmpty())artwork.put(coverPath);
        if(!thumbnailPath.isEmpty()&&!thumbnailPath.equals(coverPath))artwork.put(thumbnailPath);
        String heroPath=artwork.optString(0,"");
        loadImage(backdrop,coverPath);
        LinearLayout heroContents=BiliMainUi.vertical(this);
        heroContents.setPadding(dp(16),0,dp(16),dp(16));
        hero.addView(heroContents,new FrameLayout.LayoutParams(-1,-2));
        page.addView(hero,new LinearLayout.LayoutParams(-1,-2));

        LinearLayout toolbar=MediaStyle.row(this);
        Button previous=button("",this::onBackPressed);
        MediaStyle.quiet(previous,"back","返回上一页");
        toolbar.addView(previous,new LinearLayout.LayoutParams(dp(48),dp(48)));
        toolbar.addView(new View(this),new LinearLayout.LayoutParams(0,0,1));
        Button more=button("",()->{});
        more.setTag("detailMore");
        MediaStyle.quiet(more,"more","当前影片操作");
        more.setOnClickListener(this::showDetailActions);
        toolbar.addView(more,new LinearLayout.LayoutParams(dp(48),dp(48)));
        heroContents.addView(toolbar,new LinearLayout.LayoutParams(-1,-2));

        LinearLayout identity=MediaStyle.row(this);
        identity.setPadding(0,dp(8),0,0);
        identity.setGravity(Gravity.CENTER_VERTICAL);
        ImageView poster=BiliMainUi.roundedPoster(this);
        poster.setId(R.id.mobile_detail_poster);
        poster.setScaleType(ImageView.ScaleType.FIT_CENTER);
        poster.setBackground(MediaStyle.surface(this,MediaStyle.SURFACE,0,12));
        poster.setClipToOutline(true);
        poster.setContentDescription("放大封面："+work.optString("title"));
        poster.setOnClickListener(view->{if(artwork.length()>0)showGallery(artwork,0);else message("此影片暂无封面");});
        identity.addView(poster,new LinearLayout.LayoutParams(dp(120),dp(180)));
        loadImage(poster,heroPath);
        LinearLayout info=BiliMainUi.vertical(this);
        info.setPadding(dp(4),0,0,0);
        TextView title=text(work.optString("title"),22,MediaStyle.TEXT);
        DetailPresentation.titleWeight(title);
        title.setMaxLines(4);
        title.setEllipsize(android.text.TextUtils.TruncateAt.END);
        androidx.core.view.ViewCompat.setAccessibilityHeading(title,true);
        title.setMinHeight(dp(48));
        title.setGravity(Gravity.CENTER_VERTICAL);
        info.addView(title);
        title.setOnClickListener(view->title.setMaxLines(title.getMaxLines()==4?Integer.MAX_VALUE:4));

        JSONArray files=work.optJSONArray("files");
        if(files==null)files=new JSONArray();
        JSONObject resume=work.optJSONObject("resume");
        long resumeFileId=work.optLong("resume_file_id");
        double position=resume==null?work.optDouble("position",0):resume.optDouble("position",work.optDouble("position",0));
        double duration=resume==null?0:resume.optDouble("duration",0);
        double totalDuration=0;
        for(int i=0;i<files.length();i++){
            JSONObject file=files.getJSONObject(i);
            totalDuration+=file.optDouble("duration",0);
            if(duration<=0&&file.optLong("id")==resumeFileId)duration=file.optDouble("duration",0);
        }
        if(duration<=0&&files.length()==1)duration=totalDuration;
        String category=work.optString("kind").equals("series")?"电视剧":work.optString("kind").equals("vr")?"VR 电影":work.optString("kind").equals("fans")?"Fans视频":work.optString("kind").equals("movie")?"电影":"视频";
        java.util.ArrayList<String> metadata=new java.util.ArrayList<>();
        String release=MediaDates.label(work);
        if(!release.isEmpty())metadata.add(release);
        metadata.add(category);
        if(totalDuration>0)metadata.add(getString(R.string.mobile_detail_compact_minutes,(int)(totalDuration/60)));
        if(!work.isNull("community_rating"))metadata.add(String.format(java.util.Locale.ROOT,"★%.1f",work.optDouble("community_rating")));
        TextView facts=text(android.text.TextUtils.join(" · ",metadata),12,net.lumen.media.ui.theme.NativeActionTokens.onSurfaceVariant(true));
        facts.setTag("detailMetadata");
        facts.setPadding(0,dp(8),0,0);
        facts.setMaxLines(2);
        facts.setEllipsize(android.text.TextUtils.TruncateAt.END);
        facts.setTooltipText(facts.getText());
        info.addView(facts);
        if(artwork.length()>1){
            Button previewThumbnail=button(getString(R.string.mobile_detail_preview_thumbnail),()->showGallery(artwork,1));
            previewThumbnail.setTag("detailThumbnailAction");
            BiliMainUi.lightAction(previewThumbnail,"",false);
            info.addView(previewThumbnail);
        }
        identity.addView(info,new LinearLayout.LayoutParams(0,-2,1));
        heroContents.addView(identity,new LinearLayout.LayoutParams(-1,-2));

        LinearLayout body=BiliMainUi.vertical(this);
        body.setPadding(dp(16),0,dp(16),0);
        page.addView(body,new LinearLayout.LayoutParams(-1,-2));
        int remaining=(int)Math.ceil(Math.max(0,duration-position)/60);
        String primaryLabel=position<=0?getString(R.string.mobile_detail_play):
            duration>0?getString(R.string.mobile_detail_resume_remaining,remaining):getString(R.string.mobile_detail_resume);
        Button play=button(primaryLabel,()->startPlayer(resumeFileId,false));
        play.setTag("detailPlay");
        MediaStyle.button(play,true,false,false);
        MediaStyle.icon(play,"play",true);
        DetailPresentation.pillButton((com.google.android.material.button.MaterialButton)play);
        play.setEnabled(work.optInt("file_count")>0);
        body.addView(play,new LinearLayout.LayoutParams(-1,dp(48)));
        if(position>0&&(duration>0||resume!=null&&!resume.optString("label").isEmpty())){
            String label=duration>0?getString(R.string.mobile_detail_progress_time,(int)(position/60),remaining):resume.optString("label");
            TextView resumeInfo=text(label,12,MUTED);
            resumeInfo.setPadding(0,dp(8),0,dp(8));
            resumeInfo.setTag("detailResumeInfo");
            body.addView(resumeInfo);
            if(duration>0)body.addView(DetailPresentation.progress(this,position,duration),new LinearLayout.LayoutParams(-1,dp(4)));
        }
        LinearLayout personal=MediaStyle.actionRow(this);personal.setTag("detailPersonalActions");personal.setPadding(0,dp(8),0,dp(8));
        Button favoriteAction=markButton(work,"favorite",false),watchlistAction=markButton(work,"watchlist",false);personal.addView(favoriteAction,new LinearLayout.LayoutParams(0,-2,1));personal.addView(watchlistAction,new LinearLayout.LayoutParams(0,-2,1));
        Button score=button(work.isNull("rating")?"评分":work.optInt("rating")+" 分",()->showWorkRating(work));score.setContentDescription("我的评分");score.setTag("rating:"+work.optLong("id"));detailAction(score,"star",!work.isNull("rating"));personal.addView(score,new LinearLayout.LayoutParams(0,-2,1));body.addView(personal);
        LinearLayout overviewSection=DetailPresentation.section(body,getString(R.string.mobile_detail_overview));
        String synopsis=work.optString("overview","");
        if(synopsis.trim().isEmpty()||synopsis.equals("null")){
            overviewSection.addView(DetailPresentation.empty(this,R.drawable.design_system_library,getString(R.string.mobile_detail_no_overview)));
        }else{
            overviewSection.addView(new DetailPresentation.Synopsis(this,synopsis));
        }
        String fileHeading=work.optString("kind").equals("series")?"季与集":work.optString("kind").equals("fans")?"作者视频":getString(R.string.mobile_detail_files);
        LinearLayout videoSection=DetailPresentation.section(body,fileHeading);
        if(files.length()==0)videoSection.addView(DetailPresentation.empty(this,R.drawable.design_system_library,getString(R.string.mobile_detail_no_files)));
        LinearLayout episodes=MediaStyle.actionColumn(this);episodes.setTag("detailFileActions");
        final long renderedLibraryScope=browseLibraryScope();final String seasonKey=(api==null?"":api.connection.base)+":"+renderedLibraryScope+":"+work.optLong("id");
        java.util.ArrayList<Integer> seasonValues=new java.util.ArrayList<>();seasonValues.add(-1);
        java.util.TreeSet<Integer> available=new java.util.TreeSet<>();for(int j=0;j<files.length();j++)available.add(EpisodeLabels.season(files.getJSONObject(j)));seasonValues.addAll(available);
        int previousSeason=detailSeasons.getOrDefault(seasonKey,-1);final int selectedSeason=seasonValues.contains(previousSeason)?previousSeason:-1;
        if(work.optString("kind").equals("series")){
            java.util.ArrayList<String> seasonNames=new java.util.ArrayList<>();for(int value:seasonValues)seasonNames.add(EpisodeLabels.season(this,value));
            SearchDropdown seasons=new SearchDropdown(this);seasons.setTag("detailSeasonSelector");seasons.setInputType(InputType.TYPE_NULL);seasons.setContentDescription(getString(R.string.episode_season_label));
            seasons.setAdapter(new ArrayAdapter<>(seasons.getContext(),android.R.layout.simple_list_item_1,seasonNames));seasons.setText(EpisodeLabels.season(this,selectedSeason),false);
            LinearLayout.LayoutParams seasonLayout=new LinearLayout.LayoutParams(-1,-2);seasonLayout.bottomMargin=dp(12);videoSection.addView(SearchDropdown.row(seasons,getString(R.string.episode_season_label)),seasonLayout);
            seasons.setOnItemClickListener((parent,view,index,id)->{int selected=seasonValues.get(index);detailSeasons.put(seasonKey,selected);filterEpisodeSeason(episodes,selected);});
        }
        if(files.length()>0)videoSection.addView(episodes);
        for(int i=0;i<files.length();i++) {
            JSONObject file=files.getJSONObject(i);long id=file.getLong("id");String name=EpisodeLabels.file(this,file,work.optString("kind").equals("series"),i+1);
            LinearLayout episode=new LinearLayout(this);episode.setOrientation(LinearLayout.VERTICAL);episode.setTag(EpisodeLabels.season(file));episodes.addView(episode);
            LinearLayout fileContent=BiliMainUi.vertical(this);
            fileContent.setPadding(dp(12),dp(8),dp(12),dp(8));
            fileContent.setMinimumHeight(dp(56));
            TextView fileName=text(name,14,MediaStyle.TEXT);
            fileName.setMaxLines(1);
            fileName.setEllipsize(android.text.TextUtils.TruncateAt.END);
            fileContent.addView(fileName);
            double fileDuration=file.optDouble("duration",0);
            String fileInfo=fileDuration>0?getString(R.string.mobile_detail_minutes,(int)(fileDuration/60)):getString(R.string.mobile_detail_unknown_time);
            if(file.optLong("size")>0)fileInfo+=" · "+android.text.format.Formatter.formatShortFileSize(this,file.optLong("size"));
            TextView fileFacts=text(fileInfo,12,MUTED);
            fileFacts.setPadding(0,dp(4),0,dp(8));
            fileContent.addView(fileFacts);
            double watched=file.optInt("completed")==1||file.optBoolean("completed")?fileDuration:
                file.optDouble("position",id==resumeFileId?position:0);
            fileContent.addView(DetailPresentation.progress(this,watched,fileDuration),new LinearLayout.LayoutParams(-1,dp(4)));
            View playEpisode=BiliMainUi.groupCard(this,fileContent);
            playEpisode.setTag("episode:"+id);
            playEpisode.setContentDescription(name+" · "+fileInfo);
            playEpisode.setFocusable(true);
            playEpisode.setOnClickListener(v->startActivity(playerIntent(work.optLong("id"),id,false,renderedLibraryScope)));
            playEpisode.setOnLongClickListener(v->{watchAction(work.optLong("id"),id);return true;});
            episode.addView(playEpisode);
            if(!file.optString("overview").isEmpty())episode.addView(text(file.optString("overview"),14,MUTED));
            JSONArray episodeStills=file.optJSONArray("stills");
            if(episodeStills!=null&&episodeStills.length()>0){
                HorizontalScrollView shots=new HorizontalScrollView(this);LinearLayout images=new LinearLayout(this);
                for(int j=0;j<episodeStills.length();j++){
                    ImageView shot=new ImageView(this);shot.setScaleType(ImageView.ScaleType.FIT_CENTER);
                    images.addView(shot,new LinearLayout.LayoutParams(dp(240),dp(150)));loadImage(shot,episodeStills.optString(j));final int shotIndex=j;shot.setOnClickListener(v->showGallery(episodeStills,shotIndex));
                }
                shots.addView(images);episode.addView(shots);
            }
        }
        filterEpisodeSeason(episodes,selectedSeason);
        LinearLayout tagSection=DetailPresentation.section(body,getString(R.string.mobile_detail_tags));
        JSONArray tags=work.optJSONArray("tags");
        if(tags==null||tags.length()==0){
            tagSection.addView(DetailPresentation.empty(this,R.drawable.design_system_filter,getString(R.string.mobile_detail_no_tags)));
        }else{
            ChipLayout chips=new ChipLayout(this,8);
            for(int i=0;i<tags.length();i++){
                String tag=tags.optString(i);
                com.google.android.material.chip.Chip chip=BiliMainUi.suggestionChip(this,tag,()->filterMetadata("tag",tag));
                chip.setChipMinHeight(dp(32));
                chips.addView(chip);
            }
            tagSection.addView(chips);
        }

        LinearLayout castSection=DetailPresentation.section(body,getString(R.string.mobile_detail_cast));
        JSONArray actors=work.optJSONArray("actors");
        HorizontalScrollView castScroll=new HorizontalScrollView(this);
        castScroll.setHorizontalScrollBarEnabled(false);
        LinearLayout cast=MediaStyle.row(this);
        cast.setGravity(Gravity.TOP);
        castScroll.addView(cast);
        if(actors!=null)for(int i=0;i<actors.length();i++){
            JSONObject person=actors.optJSONObject(i);
            if(person==null)continue;
            String actor=person.optString("name"),photo=person.optString("photo","");
            if(actor.isEmpty())continue;
            LinearLayout card=BiliMainUi.vertical(this);
            card.setGravity(Gravity.CENTER_HORIZONTAL);
            FrameLayout portrait=new FrameLayout(this);
            portrait.setBackground(MediaStyle.surface(this,MediaStyle.SURFACE,0,28));
            portrait.setClipToOutline(true);
            TextView initial=text(actor.substring(0,actor.offsetByCodePoints(0,1)),22,BLUE);
            initial.setGravity(Gravity.CENTER);
            initial.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            portrait.addView(initial,new FrameLayout.LayoutParams(-1,-1));
            if(!photo.isEmpty()&&!photo.equals("null")){
                ImageView face=BiliMainUi.avatar(this,56);
                face.setBackgroundColor(Color.TRANSPARENT);
                face.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
                portrait.addView(face,new FrameLayout.LayoutParams(-1,-1));
                loadImage(face,photo);
                portrait.setOnLongClickListener(view->{
                    String credit=person.optString("photo_attribution","")+"\n"+person.optString("photo_license","")+"\n"+person.optString("photo_page",person.optString("photo_source_url",""));
                    showDialog(new AlertDialog.Builder(this).setTitle(actor+" · 头像来源 / 许可").setMessage(credit.trim().isEmpty()?"来源未提供署名资料":credit.trim()).setPositiveButton("关闭",null));
                    return true;
                });
            }
            portrait.setContentDescription(getString(R.string.mobile_detail_actor_photo,actor));
            portrait.setOnClickListener(view->filterMetadata("actor",actor));
            card.setOnClickListener(view->filterMetadata("actor",actor));
            card.addView(portrait,new LinearLayout.LayoutParams(dp(56),dp(56)));
            TextView actorName=text(actor,12,MediaStyle.TEXT);
            actorName.setTag("actorName:"+actor);
            actorName.setGravity(Gravity.CENTER);
            actorName.setMaxLines(2);
            actorName.setEllipsize(android.text.TextUtils.TruncateAt.END);
            actorName.setPadding(0,dp(4),0,dp(4));
            card.addView(actorName,new LinearLayout.LayoutParams(-1,-2));
            cast.addView(card,new LinearLayout.LayoutParams(dp(84),-2));
        }
        if(cast.getChildCount()>0)castSection.addView(castScroll);
        else castSection.addView(DetailPresentation.empty(this,R.drawable.design_system_mine,getString(R.string.mobile_detail_no_cast)));

        LinearLayout bookmarkSection=DetailPresentation.section(body,getString(R.string.mobile_detail_bookmarks));
        addDetailBookmarks(bookmarkSection,work,()->{});
        LinearLayout sourceSection=DetailPresentation.section(body,getString(R.string.mobile_detail_sources));
        JSONArray sources=work.optJSONArray("sources");
        if(sources==null||sources.length()==0){
            sourceSection.addView(DetailPresentation.empty(this,R.drawable.design_system_connections,getString(R.string.mobile_detail_no_sources)));
        }else for(int i=0;i<sources.length();i++){
            JSONObject source=sources.getJSONObject(i);
            String url=source.optString("url");
            String line=source.optString("site");
            if(!source.isNull("rating"))line+=String.format(java.util.Locale.ROOT," · ★%.1f",source.optDouble("rating"));
            sourceSection.addView(button(line+"  ↗",()->PrivateBrowserActivity.open(this,url)));
        }
        JSONArray stills=work.optJSONArray("stills");
        if(stills!=null&&stills.length()>0){
            body.addView(text("剧照",21,Color.WHITE));
            HorizontalScrollView gallery=new HorizontalScrollView(this);LinearLayout images=new LinearLayout(this);
            ImageView expanded=new ImageView(this);expanded.setScaleType(ImageView.ScaleType.FIT_CENTER);expanded.setVisibility(View.GONE);
            for(int i=0;i<stills.length();i++){
                String path=stills.optString(i);ImageView image=new ImageView(this);image.setScaleType(ImageView.ScaleType.FIT_CENTER);
                LinearLayout.LayoutParams size=new LinearLayout.LayoutParams(dp(280),dp(180));size.setMargins(0,0,dp(12),0);images.addView(image,size);loadImage(image,path);
                final int imageIndex=i;image.setOnClickListener(v->showGallery(stills,imageIndex));
            }
            gallery.addView(images);body.addView(gallery);body.addView(expanded,new LinearLayout.LayoutParams(-1,dp(300)));
        }
        JSONArray downloads=work.optJSONArray("download_url");
        if(downloads!=null&&downloads.length()>0){
            body.addView(text("下载资源",21,Color.WHITE));
            TextView directory=text("保存到电脑："+work.optString("download_directory","分类默认目录"),13,MUTED);body.addView(directory);
            body.addView(button("更改本片在电脑上的下载目录",()->{
                EditText input=new EditText(this);input.setSingleLine(true);input.setText(work.optString("download_directory"));
                showDialog(new AlertDialog.Builder(this).setTitle("电脑端保存目录").setMessage("填写电脑上的完整路径；留空恢复分类默认目录。").setView(input)
                    .setPositiveButton("保存",(dialog,which)->request(()->api.post("/api/works/"+work.optLong("id")+"/download-directory",new JSONObject().put("directory",input.getText().toString().trim())),result->{
                        work.put("download_directory",result.getString("directory"));directory.setText("保存到电脑："+result.getString("directory"));
                    })).setNegativeButton("取消",null));
            }));
            TextView status=text(getString(R.string.download_destination_help),13,MUTED);body.addView(status);
            LinearLayout downloadActions=MediaStyle.actionColumn(this);downloadActions.setTag("detailDownloadActions");body.addView(downloadActions);
            for(int i=0;i<downloads.length();i++){
                JSONObject entry=downloads.optJSONObject(i);if(entry==null)continue;final int index=i;
                downloadActions.addView(button(entry.optString("description","下载"),()->chooseDownloadTarget(work,index,status)));
            }
            downloadActions.addView(button("外部下载完成，检查文件并入库",()->chooseDownloadTarget(work,-1,status)));

            String task=getSharedPreferences("download-tasks",0).getString(Long.toString(work.optLong("id")),"");
            if(!task.isEmpty())pollDownload(task,work.optLong("id"),status,generation);
        }
    }
    private void chooseDownloadTarget(JSONObject work,int index,TextView status) {
        boolean importing = index < 0;
        JSONArray choices = work.optJSONArray("download_targets");
        long workId = work.optLong("id");
        if (choices == null || choices.length() == 0 || importing && work.optBoolean("external_download_pending")) {
            submitDownload(workId,index,status,null);
            return;
        }
        String[] labels = new String[choices.length()];
        int[] selected = {0};
        long scope = browseLibraryScope();
        for (int i=0;i<choices.length();i++) {
            JSONObject choice = choices.optJSONObject(i);
            labels[i] = choice.optString("label");
            if (choice.optString("kind").equals(work.optString("kind")) &&
                    LibraryScope.read(choice) == (scope == 0 ? LibraryScope.BUILTIN : scope)) selected[0] = i;
        }
        showDialog(new AlertDialog.Builder(this).setTitle(R.string.download_destination_title)
                .setSingleChoiceItems(labels,selected[0],(dialog,which)->selected[0]=which)
                .setPositiveButton(importing?R.string.download_destination_import:R.string.download_destination_confirm,
                        (dialog,which)->submitDownload(workId,index,status,choices.optJSONObject(selected[0])))
                .setNegativeButton(R.string.global_shuffle_cancel,null));
    }
    private void submitDownload(long workId,int index,TextView status,JSONObject target) {
        boolean importing = index < 0;
        String path = "/api/works/" + workId + (importing ? "/import-downloads" : "/downloads");
        request(()->{
            JSONObject payload = importing ? new JSONObject().put("check",true) : new JSONObject().put("index",index);
            if (target != null) payload.put("kind",target.getString("kind")).put("media_library_id",target.get("media_library_id"));
            return api.post(path,payload);
        },result->{
            String task = result.getString("task_id");
            status.setText("已加入电脑端下载队列…");
            getSharedPreferences("download-tasks",0).edit().putString(Long.toString(workId),task).apply();
            pollDownload(task,workId,status,generation);
        });
    }
    private void pollDownload(String task,long workId,TextView status,int ticket){
        if(isDestroyed()||generation!=ticket||detailId!=workId)return;
        request(()->api.get("/api/downloads/"+task),state->{
            String phase=state.optString("status");JSONObject payload=state.optJSONObject("payload"),result=state.optJSONObject("result");
            if(phase.equals("done")){
                getSharedPreferences("download-tasks",0).edit().remove(Long.toString(workId)).apply();
                JSONArray errors=result==null?null:result.optJSONArray("errors");
                message(errors!=null&&errors.length()>0?"检查完成，部分文件尚未入库，请确认下载器已完成下载":"下载文件已加入影视库");openDetail(workId);return;
            }
            if(phase.equals("external")){
                if(detail!=null&&detail.optLong("id")==workId)detail.put("external_download_pending",true);
                String directory=result==null?"":result.optString("directory");
                status.setText("已交给电脑端下载器，目录："+directory+(result!=null&&!result.optBoolean("directory_sent")?"\n"+result.optString("message"):"")+"\n外部下载完成后，点击下方检查入库。");return;
            }
            if(phase.equals("failed")||phase.equals("partial")||phase.equals("cancelled")){status.setText("下载未完成："+state.optString("error","请检查电脑端任务"));return;}
            status.setText(phase.equals("paused")?"电脑端已暂停后台队列…":phase.equals("queued")?"等待电脑端下载…":phase.equals("importing")?"视频已保存，正在补充影视资料…":payload==null?"电脑端正在下载…":payload.optString("message","电脑端正在下载…"));
            downloadUpdates.postDelayed(()->pollDownload(task,workId,status,ticket),1000);
        });
    }
    private void filterMetadata(String field,String value){
        NavigationState state=new NavigationState();state.mediaLibraryId=mediaLibraryId;state.mediaLibraryName=mediaLibraryName;state.savedListScope=savedListScope;
        state.kind=kind;state.query=query;state.tag=tagFilter;state.actor=actorFilter;state.yearMin=yearMinFilter;state.yearMax=yearMaxFilter;state.ratingMin=ratingMinFilter;state.tagsAll=tagsAllFilter;
        state.tagsAny=tagsAnyFilter;state.tagsNot=tagsNotFilter;state.sort=sortField;state.watch=watchFilter;state.list=savedList;state.descending=sortDescending;
        state.discoverySort=discoverySort;state.discoveryDescending=discoveryDescending;
        state.discoveryOnline=discoveryOnline;state.discoveryProvider=discoveryProvider;state.searchTask=discoverySearchTask;state.searchState=discoverySearchState;state.searchMessage=discoverySearchMessage;state.searchErrors=discoverySearchErrors;state.resultIds=discoveryResultIds==null?null:discoveryResultIds.toString();
        state.resultTag=discoveryResultTag;state.nextSearchFilters=discoveryNextSearchFilters!=null;
        state.mainPage=mainPage;state.actorPhoto=actorPhoto;state.actorPhotoName=actorPhotoName;state.watchlistOnly=watchlistOnly;state.dislikedOnly=dislikedOnly;state.favorites=favorites;state.recommended=recommended;state.discovery=discovery;state.actresses=actresses;
        state.gridIndex=discoveryGridIndex;state.gridScroll=discoveryGridScroll;state.offset=offset;state.scroll=browseScroll==null?0:browseScroll.getScrollY();
        state.detailScroll=detailScroll==null?0:detailScroll.getScrollY();
        try{state.detail=detailId>0&&detail!=null?new JSONObject(detail.toString()):null;}catch(Exception ignored){}
        navigationHistory.addLast(state);while(navigationHistory.size()>20)navigationHistory.removeFirst();
        long scope=browseLibraryScope();
        savedList="";savedListScope=0;if(scope>0)mediaLibraryId=scope;
        watchFilter="";tagFilter=field.equals("tag")?value:"";actorFilter=field.equals("actor")?value:"";
        yearMinFilter="";yearMaxFilter="";ratingMinFilter="";tagsAllFilter="";tagsAnyFilter="";tagsNotFilter="";discoveryNextSearchFilters=null;favorites=false;watchlistOnly=false;dislikedOnly=false;mainPage="library";recommended=false;discovery=state.discovery;actresses=false;discoveryOnline=false;query="";
        kind=scope==LibraryScope.BUILTIN&&detail!=null?detail.optString("kind",state.kind):"";showLibrary();
    }
    private void restoreNavigation(){
        NavigationState state=navigationHistory.removeLast();actorPhoto=state.actorPhoto==null?"":state.actorPhoto;actorPhotoName=state.actorPhotoName==null?"":state.actorPhotoName;
        mediaLibraryId=state.mediaLibraryId;mediaLibraryName=state.mediaLibraryName==null?"":state.mediaLibraryName;savedListScope=state.savedListScope;
        kind=state.kind;query=state.query;tagFilter=state.tag;actorFilter=state.actor;yearMinFilter=state.yearMin;yearMaxFilter=state.yearMax;ratingMinFilter=state.ratingMin;tagsAllFilter=state.tagsAll;
        tagsAnyFilter=state.tagsAny==null?"":state.tagsAny;tagsNotFilter=state.tagsNot==null?"":state.tagsNot;sortField=state.sort;watchFilter=state.watch;savedList=state.list;sortDescending=state.descending;
        discoverySort=state.discoverySort;discoveryDescending=state.discoveryDescending;
        discoveryOnline=state.discoveryOnline;discoveryProvider=state.discoveryProvider;discoverySearchTask=state.searchTask;discoverySearchState=state.searchState;discoverySearchMessage=state.searchMessage;discoverySearchErrors=state.searchErrors;
        discoveryResultTag=state.resultTag;
        try{discoveryResultIds=state.resultIds==null?null:new JSONArray(state.resultIds);}catch(Exception ignored){discoveryResultIds=null;}
        mainPage=state.mainPage;watchlistOnly=state.watchlistOnly;dislikedOnly=state.dislikedOnly;favorites=state.favorites;recommended=state.recommended;discovery=state.discovery;actresses=state.actresses;
        discoveryNextSearchFilters=state.nextSearchFilters?discoveryFilterState():null;discoveryGridIndex=state.gridIndex;discoveryGridScroll=state.gridScroll;discoveryRestoreScroll=discovery;showLibrary();restoreOffset=Math.max(1,state.offset);restoreScroll=state.scroll;
        if(state.detail!=null){
            browseRoot=root;
            try{renderDetail(state.detail);ScrollView target=detailScroll;if(target!=null)target.post(()->target.scrollTo(0,state.detailScroll));}
            catch(Exception error){message(error.getMessage());}
        }
    }
    private void returnLibrary(){
        if(fansAuthor!=null){disposeFansAuthor();imageRequests.cancelPage();}
        if(browseRoot!=null&&detail!=null){
            long id=detail.optLong("id");JSONObject record=browseRecords.get(id);
            if(record!=null){
                try{for(String field:new String[]{"favorite","watchlist","rating","watch_state","liked","disliked"})record.put(field,detail.opt(field));}catch(Exception ignored){}
                if(discovery&&discoveryCoordinator!=null)discoveryCoordinator.personalChanged(id,record);else{
                Button favorite=browseRoot.findViewWithTag("mark:"+id+":favorite");
                if(favorite!=null){markStyle(favorite,record,"favorite",record.optInt("favorite")==1,true);favorite.setEnabled(true);}
                if((favorites&&record.optInt("favorite")==0)||(watchlistOnly&&record.optInt("watchlist")==0)||(dislikedOnly&&record.optInt("disliked")==0)||(!watchFilter.isEmpty()&&!watchFilter.equals(record.optString("watch_state")))){
                    View card=browseRoot.findViewWithTag("card:"+id);if(card!=null&&card.getParent() instanceof android.view.ViewGroup){((android.view.ViewGroup)card.getParent()).removeView(card);offset=Math.max(0,offset-1);int position=browsePositions.getOrDefault(id,-1);browsePositions.remove(id);for(Long key:new java.util.ArrayList<>(browsePositions.keySet()))if(browsePositions.get(key)>position)browsePositions.put(key,browsePositions.get(key)-1);}
                }
                }
            }
        }
        detailId=0;renderedDetailId=0;detailScroll=null;generation++;
        if(browseRoot!=null){root=browseRoot;setContentView(root);if(discovery&&discoveryCoordinator!=null){discoveryEdgeToEdge();discoveryCoordinator.setActive(true);}imageRequests.restore(api,root);browseRoot=null;if(browseLoading!=null){content.removeView(browseLoading);browseLoading=null;loadPage();}if(discovery&&discoveryOnline&&!discoverySearchTask.isEmpty()&&discoverySearchBusy())pollDiscoverySearch(discoverySearchTask,generation);}else showLibrary();
    }
    private void sorting(){
        if(discovery){
            if(discoveryCoordinator!=null)discoveryCoordinator.onSelectSort(discoverySort);return;
        }
        showDialog(new AlertDialog.Builder(this).setTitle("排序").setItems(new String[]{"入库时间","名称","上映 / 首播日期","个人评分","时长","切换升序 / 降序"},(d,index)->{
            if(index==5)sortDescending=!sortDescending;else sortField=new String[]{"added","title","year","rating","duration"}[index];
            getSharedPreferences("catalog",0).edit().putString("sort",sortField).putBoolean("descending",sortDescending).apply();showLibrary();
        }));
    }
    private void smartLists(){
        LinearLayout page=utility("lists","智能片单");LinearLayout tools=MediaStyle.row(this);TextView subtitle=text("按保存的筛选条件组织影片",14,MUTED);tools.addView(subtitle,new LinearLayout.LayoutParams(0,-2,1));Button create=button("＋ 新建",()->{resetBrowseFilters();mainPage="library";creatingSmartList=true;showLibrary();showFilters();});BiliMainUi.lightAction(create,"",false);create.setTag("newSmartList");tools.addView(create);page.addView(tools);
        TextView loading=text("正在读取片单…",14,MUTED);page.addView(loading);
        request(()->api.get("/api/lists"),result->{
            page.removeView(loading);JSONArray lists=result.getJSONArray("items");if(lists.length()==0){page.addView(text("还没有片单。进入媒体库筛选影片后，在当前列表操作中保存片单。",15,MUTED));return;}
            for(int i=0;i<lists.length();i++){
                JSONObject list=lists.getJSONObject(i);String name=list.optString("name");JSONObject filters=list.optJSONObject("filters");String summary=listSummary(filters);View card=BiliMainUi.playlistCard(this,name,summary,()->openSmartList(name,filters));card.setTag("smartList:"+name);LinearLayout.LayoutParams size=new LinearLayout.LayoutParams(-1,-2);size.setMargins(0,dp(12),0,0);page.addView(card,size);
                card.setOnLongClickListener(v->{showDialog(new AlertDialog.Builder(this).setTitle(name).setMessage(summary).setPositiveButton("打开片单",(d,which)->openSmartList(name,filters)).setNegativeButton("关闭",null));return true;});
                request(()->api.get("/api/works?offset=0&limit=3&list="+android.net.Uri.encode(name)),reply->{FrameLayout art=card.findViewWithTag("playlistArtwork");JSONArray works=reply.optJSONArray("items");if(works!=null&&works.length()>0){art.removeAllViews();for(int j=0;j<Math.min(3,works.length());j++){ImageView poster=new ImageView(this);poster.setScaleType(ImageView.ScaleType.CENTER_CROP);FrameLayout.LayoutParams image=new FrameLayout.LayoutParams(dp(56),dp(84));image.leftMargin=dp(j*18);image.topMargin=dp(12-j*5);art.addView(poster,image);loadImage(poster,works.optJSONObject(j).optString("cover"));}}TextView count=text("共 "+reply.optInt("total")+" 部",12,MUTED);count.setTag("playlistCount:"+name);card.setContentDescription(name+" · "+reply.optInt("total")+" 部 · "+summary);if(card instanceof android.view.ViewGroup){android.view.ViewGroup row=(android.view.ViewGroup)((android.view.ViewGroup)card).getChildAt(0);android.view.ViewGroup labels=(android.view.ViewGroup)row.getChildAt(1);labels.addView(count,1);}},error->{});
            }
            page.addView(text("从媒体库筛选后，可在当前列表操作中保存为智能片单",13,MUTED));
        },error->{loading.setText("读取失败："+error);page.addView(button("重试",this::smartLists));});
    }
    private void openSmartList(String name,JSONObject stored){
        utilityPage="";resetBrowseFilters();mainPage="mine";savedList=name;savedListScope=LibraryScope.read(stored);if(stored!=null){String sort=stored.optString("sort","added");sortField=java.util.Arrays.asList("added","title","year","rating","duration").contains(sort)?sort:"added";sortDescending=stored.optBoolean("descending",true);}showLibrary();
    }
    private String listSummary(JSONObject filters){
        if(filters==null)return "已保存的筛选条件";java.util.ArrayList<String> labels=new java.util.ArrayList<>();if(filters.optBoolean("favorite"))labels.add("已收藏");if(filters.optBoolean("watchlist"))labels.add("想看");if(filters.optBoolean("disliked"))labels.add("不喜欢");if(filters.has("rating_min"))labels.add("评分 ≥ "+filters.optInt("rating_min"));if(!filters.optString("watch_state").isEmpty())labels.add(filters.optString("watch_state").equals("unwatched")?"未看":filters.optString("watch_state").equals("completed")?"已完成":"观看中");for(String key:new String[]{"tags_all","tags_any","tags_not"}){JSONArray tags=filters.optJSONArray(key);if(tags!=null&&tags.length()>0)labels.add((key.equals("tags_not")?"排除 ":key.equals("tags_any")?"任一 ":"")+android.text.TextUtils.join("、",jsonStrings(tags)));}if(!filters.optString("actor").isEmpty())labels.add(filters.optString("actor"));return labels.isEmpty()?"已保存的筛选条件":android.text.TextUtils.join(" · ",labels);
    }
    private java.util.List<String> jsonStrings(JSONArray array){java.util.ArrayList<String> values=new java.util.ArrayList<>();for(int i=0;i<array.length();i++)values.add(array.optString(i));return values;}
    void saveSmartList(){
        EditText input=new EditText(this);input.setSingleLine(true);input.setHint("片单名称（同名会覆盖）");
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("保存当前筛选为片单").setView(input).setPositiveButton("保存",null).setNegativeButton("取消",null).create();dialog.show();MediaStyle.sheet(dialog);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view->{
            if(input.getText().toString().trim().isEmpty()){input.setError("请输入片单名称");return;}
            try{
                JSONObject filters=new JSONObject().put("query",query).put("sort",sortField).put("descending",sortDescending);
                if(!kind.isEmpty())filters.put("kinds",new JSONArray().put(kind));if(favorites)filters.put("favorite",true);if(watchlistOnly)filters.put("watchlist",true);if(dislikedOnly)filters.put("disliked",true);
                long scope=browseLibraryScope();if(scope!=0)filters.put("media_library_id",LibraryScope.value(scope));
                JSONArray tags=new JSONArray();if(!tagFilter.isEmpty())tags.put(tagFilter);if(!tagsAllFilter.isEmpty())for(String tag:tagsAllFilter.split("[,，]"))if(!tag.trim().isEmpty())tags.put(tag.trim());if(tags.length()>0)filters.put("tags_all",tags);
                for(String key:new String[]{"tags_any","tags_not"}){String raw=key.equals("tags_any")?tagsAnyFilter:tagsNotFilter;JSONArray values=new JSONArray();for(String value:raw.split("[,，]"))if(!value.trim().isEmpty())values.put(value.trim());if(values.length()>0)filters.put(key,values);}
                if(!actorFilter.isEmpty())filters.put("actor",actorFilter);if(!yearMinFilter.isEmpty())filters.put("year_min",Integer.parseInt(yearMinFilter));if(!yearMaxFilter.isEmpty())filters.put("year_max",Integer.parseInt(yearMaxFilter));if(!ratingMinFilter.isEmpty())filters.put("rating_min",Integer.parseInt(ratingMinFilter));if(!watchFilter.isEmpty())filters.put("watch_state",watchFilter);
                JSONObject payload=new JSONObject().put("name",input.getText().toString().trim()).put("filters",filters);
                dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
                request(()->api.post("/api/lists",payload),ok->{dialog.dismiss();message("片单已保存，可在我的 → 智能片单查看");},error->{dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(true);input.setError("保存失败："+error);});
            }catch(Exception error){input.setError(error.getMessage());}
        });
    }
    private void watchAction(long workId,Long fileId){
        showDialog(new AlertDialog.Builder(this).setTitle("观看状态").setItems(fileId==null?new String[]{"标记已看","标记未看 / 重置进度"}:new String[]{"标记已看","标记未看 / 重置进度","从头播放"},(d,index)->{
            try{JSONObject payload=new JSONObject().put("state",index==0?"completed":"unwatched");if(fileId!=null)payload.put("file_id",fileId);else if(index==2)payload.put("file_id",detail.optLong("resume_file_id"));
                String path="/api/works/"+workId+"/watched"+LibraryScope.query(browseLibraryScope(),"?");
                request(()->api.post(path,payload),ok->{if(index==2){startPlayer(fileId!=null?fileId:detail.optLong("resume_file_id"),false);}else openDetail(workId);});
            }catch(Exception e){message(e.getMessage());}
        }));
    }
    private void showGallery(JSONArray paths,int start){
        if(paths.length()==0)return;
        android.app.Dialog dialog=new android.app.Dialog(this,android.R.style.Theme_Material_NoActionBar_Fullscreen);
        LinearLayout page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);page.setBackgroundColor(Color.BLACK);
        int[] index={start};ZoomImage[] image={null};TextView title=text("",16,Color.WHITE);
        Runnable render=()->{title.setText((index[0]+1)+" / "+paths.length()+" · 双指缩放，缩小时左右滑动切换");image[0].resetZoom();image[0].setImageDrawable(null);loadImage(image[0],paths.optString(index[0]));};
        image[0]=new ZoomImage(this,delta->{index[0]=(index[0]+delta+paths.length())%paths.length();render.run();});
        page.addView(title);page.addView(image[0],new LinearLayout.LayoutParams(-1,0,1));LinearLayout controls=MediaStyle.actionRow(this);
        controls.addView(button("上一张",()->{index[0]=(index[0]+paths.length()-1)%paths.length();render.run();}));controls.addView(button("下一张",()->{index[0]=(index[0]+1)%paths.length();render.run();}));controls.addView(button("关闭",dialog::dismiss));page.addView(controls);
        dialog.setContentView(page);dialog.show();render.run();
    }
    void queueEditor(){
        android.content.SharedPreferences prefs=getSharedPreferences("queue",0);
        try{
            final String captured=prefs.getString("ids","[]");JSONArray ids=new JSONArray(captured);
            if(ids.length()==0){showDialog(new AlertDialog.Builder(this).setTitle("手机播放队列").setMessage("队列为空。可从影片详情加入，或随机播放当前列表。此队列保存在手机，与电脑队列独立。").setPositiveButton("关闭",null));return;}
            StringBuilder queryIds=new StringBuilder();for(int i=0;i<ids.length();i++){if(i>0)queryIds.append(",");queryIds.append(ids.optLong(i));}
            request(()->api.get("/api/queue-titles?ids="+queryIds),reply->{
                if(!captured.equals(prefs.getString("ids","[]"))){message("手机队列已更新，请重新打开队列");return;}
                final String[] expected={captured};final AlertDialog[] editor={null};java.util.function.BooleanSupplier currentQueue=()->{if(expected[0].equals(prefs.getString("ids","[]")))return true;if(editor[0]!=null)editor[0].dismiss();message("手机队列已更新，请重新打开队列");return false;};
                java.util.ArrayList<Long> values=new java.util.ArrayList<>();for(int i=0;i<ids.length();i++)values.add(ids.getLong(i));JSONObject titles=reply.optJSONObject("titles");
                LinearLayout page=new LinearLayout(this);page.setOrientation(LinearLayout.VERTICAL);page.setPadding(dp(16),dp(8),dp(16),dp(8));TextView queueHint=text("手机队列与电脑独立。拖动右侧把手排序，也可用上移、下移。",13,MUTED);queueHint.setMaxLines(2);queueHint.setEllipsize(android.text.TextUtils.TruncateAt.END);page.addView(queueHint);
                ListView list=new ListView(this);list.setTag("phoneQueueItems");list.setChoiceMode(ListView.CHOICE_MODE_SINGLE);page.addView(list,new LinearLayout.LayoutParams(-1,dp(280),1));
                final int[] selected={Math.min(prefs.getInt("index",0),values.size()-1)};ArrayAdapter<String> adapter=new BiliQueueAdapter(this,index->{selected[0]=index;list.setItemChecked(index,true);});list.setAdapter(adapter);
                LinearLayout controls=MediaStyle.actionRow(this);controls.setTag("phoneQueueActions");controls.setPadding(0,dp(8),0,dp(8));
                Runnable render=()->{adapter.clear();for(int i=0;i<values.size();i++){long id=values.get(i);adapter.add((i+1)+". "+(titles==null?"作品 #"+id:titles.optString(String.valueOf(id),"已移除的作品")));}adapter.notifyDataSetChanged();if(!values.isEmpty()){selected[0]=Math.max(0,Math.min(selected[0],values.size()-1));list.setItemChecked(selected[0],true);}};
                list.setOnItemClickListener((parent,view,index,id)->selected[0]=index);
                page.addView(controls);
                list.setOnDragListener((view,event)->{
                    if(!(event.getLocalState() instanceof Integer))return false;
                    switch(event.getAction()){
                        case android.view.DragEvent.ACTION_DRAG_STARTED:return currentQueue.getAsBoolean();
                        case android.view.DragEvent.ACTION_DRAG_LOCATION:if(event.getY()<dp(40))list.smoothScrollBy(-dp(24),100);else if(event.getY()>list.getHeight()-dp(40))list.smoothScrollBy(dp(24),100);return true;
                        case android.view.DragEvent.ACTION_DROP:
                            if(!currentQueue.getAsBoolean())return false;
                            int from=(Integer)event.getLocalState(),target=list.pointToPosition((int)event.getX(),(int)event.getY());if(from<0||from>=values.size()||target<0||target>=values.size())return false;
                            long current=values.get(Math.max(0,Math.min(prefs.getInt("index",0),values.size()-1))),selectedId=values.get(Math.max(0,Math.min(selected[0],values.size()-1)));Long moving=values.remove(from);values.add(target,moving);selected[0]=values.indexOf(selectedId);String updated=new JSONArray(values).toString();prefs.edit().putString("ids",updated).putInt("index",Math.max(0,values.indexOf(current))).apply();expected[0]=updated;render.run();return true;
                        default:return true;
                    }
                });
                java.util.function.IntConsumer change=action->{
                    if(!currentQueue.getAsBoolean()||values.isEmpty())return;int index=Math.max(0,Math.min(selected[0],values.size()-1));long current=values.get(Math.max(0,Math.min(prefs.getInt("index",0),values.size()-1)));
                    if(action==0){prefs.edit().putInt("index",index).apply();Intent intent=new Intent(this,PlayerActivity.class);intent.putExtra("work_id",values.get(index));intent.putExtra("queue",true);intent.putExtra("media_library_id",prefs.getLong("media_library_id",0));startActivity(intent);return;}
                    if(action==3)values.remove(index);else {int target=action==1?index-1:index+1;if(target<0||target>=values.size())return;java.util.Collections.swap(values,index,target);selected[0]=target;}
                    String updated=new JSONArray(values).toString();prefs.edit().putString("ids",updated).putInt("index",Math.max(0,values.indexOf(current))).apply();expected[0]=updated;render.run();
                };
                String[] labels={"播放","上移","下移","移除"};for(int i=0;i<labels.length;i++){final int action=i;Button control=button(labels[i],()->change.accept(action));BiliMainUi.lightAction(control,"",false);if(control instanceof com.google.android.material.button.MaterialButton)((com.google.android.material.button.MaterialButton)control).setIcon(null);controls.addView(control,new LinearLayout.LayoutParams(0,-2,1));}
                Spinner repeat=new Spinner(this);repeat.setContentDescription("手机队列循环模式");repeat.setAdapter(new ArrayAdapter<>(this,android.R.layout.simple_spinner_dropdown_item,new String[]{"播完停止","列表循环","单部循环"}));repeat.setSelection(prefs.getInt("repeat",0));repeat.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onNothingSelected(AdapterView<?> parent){}public void onItemSelected(AdapterView<?> parent,View view,int mode,long id){prefs.edit().putInt("repeat",mode).apply();}});page.addView(repeat,new LinearLayout.LayoutParams(-1,dp(48)));
                AlertDialog dialog=new AlertDialog.Builder(this).setTitle("手机播放队列").setView(page).setNegativeButton("关闭",null).create();editor[0]=dialog;dialog.show();MediaStyle.sheet(dialog);render.run();
            });
        }catch(Exception error){message(error.getMessage());}
    }

    private PersonalState personalState(Api client,long id){
        if(personalClient!=client){personalClient=client;personalStates.clear();personalIntent=0;personalConfirmation=0;}
        PersonalState state=personalStates.get(id);if(state==null){state=new PersonalState();personalStates.put(id,state);}return state;
    }
    private long personalReadVersion(Api client){personalState(client,detailId);return personalConfirmation;}
    long beginPersonalWrite(Api client,long id,String field){
        PersonalState state=personalState(client,id);long intent=++personalIntent;
        // Favorite, liked and disliked are one mutually exclusive server operation.
        if(field.equals("favorite")||field.equals("liked")||field.equals("disliked"))for(String key:new String[]{"favorite","liked","disliked"})state.intents.put(key,intent);else state.intents.put(field,intent);return intent;
    }
    static void copyPersonal(JSONObject target,JSONObject fields){
        if(target==null||fields==null)return;try{for(String key:PERSONAL_FIELDS)if(fields.has(key))target.put(key,fields.opt(key));}catch(Exception ignored){}
    }
    JSONObject confirmPersonalWrite(Api client,long id,long intent,JSONObject fields,String field,Object value){
        JSONObject accepted=new JSONObject();if(isDestroyed()||api!=client)return accepted;PersonalState state=personalState(client,id);long confirmation=++personalConfirmation;
        try{
            if(fields==null){fields=new JSONObject().put(field,value instanceof Boolean?((Boolean)value?1:0):value);if(field.equals("favorite")){fields.put("liked",Boolean.TRUE.equals(value)?1:0);if(Boolean.TRUE.equals(value))fields.put("disliked",0);}}
            for(String key:PERSONAL_FIELDS){if(!fields.has(key))continue;PersonalValue previous=state.confirmed.get(key);if(state.intents.getOrDefault(key,0L)>intent||(previous!=null&&previous.intent>intent))continue;Object canonical=fields.opt(key);accepted.put(key,canonical);state.confirmed.put(key,new PersonalValue(canonical,intent,confirmation));}
        }catch(Exception ignored){}
        // A list write may finish while this work's older detail is already visible.
        if(detailId==id&&detail!=null&&detail.optLong("id")==id){copyPersonal(detail,accepted);refreshPersonalButtons(detail,accepted);}
        return accepted;
    }
    private void mergePersonalRead(Api client,long id,long version,JSONObject work){
        if(api!=client||personalClient!=client)return;PersonalState state=personalStates.get(id);if(state==null)return;
        // Only overlay confirmations newer than this GET, so later reads can still see external edits.
        try{for(java.util.Map.Entry<String,PersonalValue> entry:state.confirmed.entrySet()){PersonalValue value=entry.getValue();if(value.confirmation>version&&state.intents.getOrDefault(entry.getKey(),0L)<=value.intent)work.put(entry.getKey(),value.value);}}catch(Exception ignored){}
    }
    private void refreshPersonalButtons(JSONObject work,JSONObject fields){
        if(root==null)return;long id=work.optLong("id");for(String field:new String[]{"favorite","watchlist"})if(fields.has(field)){Button button=root.findViewWithTag("mark:"+id+":"+field);if(button!=null)markStyle(button,work,field,work.optInt(field)==1,false);}
        if(fields.has("rating")){Button score=root.findViewWithTag("rating:"+id);if(score!=null){score.setText(work.isNull("rating")?getString(R.string.personal_rating_unset):getString(R.string.personal_rating_value,work.optInt("rating")));detailAction(score,"star",!work.isNull("rating"));}}
    }
    private void detailAction(Button button,String icon,boolean selected){BiliMainUi.stackedAction(button,icon,selected);}
    private void markStyle(Button button,JSONObject work,String field,boolean active,boolean compact){
        String title=field.equals("favorite")?"收藏":"想看";
        button.setText(compact?"":(active?"已":"")+title);button.setContentDescription((active?"取消":"加入")+title);
        if(compact)MediaStyle.cardMark(button,field.equals("favorite")?"heart":"bookmark",active);else detailAction(button,field.equals("favorite")?"heart":"bookmark",active);
    }
    private Button markButton(JSONObject work,String field,boolean compact){
        Button button=compact?MediaStyle.cardIcon(this):button("",()->{});button.setTag("mark:"+work.optLong("id")+":"+field);markStyle(button,work,field,work.optInt(field)==1,compact);
        button.setOnClickListener(view->{
            boolean old=work.optInt(field)==1,value=!old;int ticket=generation;Api client=api;long id=work.optLong("id"),intent=beginPersonalWrite(client,id,field);
            markStyle(button,work,field,value,compact);button.setEnabled(false);
            network.execute(()->{
                try{
                    JSONObject result=client.post("/api/works/"+id+"/personal",new JSONObject().put(field,value));
                    runOnUiThread(()->{
                        if(isDestroyed())return;
                        copyPersonal(work,confirmPersonalWrite(client,id,intent,result.optJSONObject("personal"),field,value));
                        if(ticket!=generation)return;
                        Button current=root.findViewWithTag("mark:"+work.optLong("id")+":"+field);
                        if(current==null&&button.isAttachedToWindow())current=button;
                        if(current!=null){markStyle(current,work,field,work.optInt(field)==1,compact);current.setEnabled(true);}
                        if(field.equals("favorite")&&favorites&&!value&&detailId==0){View card=root.findViewWithTag("card:"+work.optLong("id"));if(card!=null&&card.getParent() instanceof android.view.ViewGroup)((android.view.ViewGroup)card.getParent()).removeView(card);}
                        message(value?"已加入"+(field.equals("favorite")?"收藏":"想看"):"已取消"+(field.equals("favorite")?"收藏":"想看"));
                    });
                }catch(Exception error){runOnUiThread(()->{
                    if(!isDestroyed()&&ticket==generation){
                        Button current=root.findViewWithTag("mark:"+work.optLong("id")+":"+field);
                        if(current==null&&button.isAttachedToWindow())current=button;
                        if(current!=null){markStyle(current,work,field,old,compact);current.setEnabled(true);}
                        message("未保存："+error.getMessage());
                    }
                });}
            });
        });return button;
    }
    private void personal(String field,Object value) {
        long id=detailId;JSONObject current=detail;Api client=api;long intent=beginPersonalWrite(client,id,field);
        request(()->client.post("/api/works/"+id+"/personal",new JSONObject().put(field,value)),result->{
            copyPersonal(current,confirmPersonalWrite(client,id,intent,result.optJSONObject("personal"),field,value));Button score=root.findViewWithTag("rating:"+id);
            if(score!=null){score.setText(current.isNull("rating")?"评分":current.optInt("rating")+" 分");detailAction(score,"star",!current.isNull("rating"));}
            message("评分已保存");
        });
    }
    private void startPlayer(long fileId,boolean queue) {
        if(fileId<=0){message("没有可播放的视频");return;}
        startActivity(playerIntent(fileId,queue));
    }
    private void filterEpisodeSeason(LinearLayout episodes,int selected){for(int i=0;i<episodes.getChildCount();i++){View row=episodes.getChildAt(i);row.setVisibility(selected==-1||Integer.valueOf(selected).equals(row.getTag())?View.VISIBLE:View.GONE);}}
    private Intent playerIntent(long fileId,boolean queue){
        return playerIntent(detailId,fileId,queue,browseLibraryScope());
    }
    private Intent playerIntent(long workId,long fileId,boolean queue,long libraryScope){
        Intent intent=new Intent(this,PlayerActivity.class);intent.putExtra("work_id",workId);intent.putExtra("file_id",fileId);intent.putExtra("queue",queue);intent.putExtra("media_library_id",libraryScope);
        intent.putExtra("browse_path",listPath().replaceFirst("offset=[0-9]+&limit=30&",""));
        intent.putExtra("browse_position",browsePositions.getOrDefault(workId,-1));return intent;
    }
    private Button globalShuffleButton(){
        Button action=button(getString(R.string.global_shuffle_action),this::showGlobalShuffle);
        action.setTag("globalShuffle");BiliMainUi.lightAction(action,"shuffle",false);action.setTextColor(BLUE);if(action instanceof com.google.android.material.button.MaterialButton)((com.google.android.material.button.MaterialButton)action).setIconTint(android.content.res.ColorStateList.valueOf(BLUE));return action;
    }
    private void showGlobalShuffle(){
        if(api==null)return;
        String saved=getSharedPreferences("global_shuffle",0).getString("scope","");
        int initial=java.util.Arrays.asList(GLOBAL_SHUFFLE_KINDS).indexOf(saved);
        final int[] selected={Math.max(0,initial)};
        LinearLayout heading=new LinearLayout(this);heading.setOrientation(LinearLayout.VERTICAL);heading.setPadding(dp(24),dp(16),dp(24),dp(8));
        heading.addView(text(getString(R.string.global_shuffle_scope_title),20,MediaStyle.TEXT));
        TextView explanation=text(getString(R.string.global_shuffle_scope_hint),12,MUTED);explanation.setTag("globalShuffleHint");explanation.setPadding(0,dp(8),0,0);heading.addView(explanation);
        AlertDialog dialog=new AlertDialog.Builder(this).setCustomTitle(heading)
            .setSingleChoiceItems(R.array.global_shuffle_scopes,selected[0],(choice,index)->selected[0]=index)
            .setNegativeButton(R.string.global_shuffle_cancel,null)
            .setNeutralButton("顺序播放",(choice,which)->{
                String scope=GLOBAL_SHUFFLE_KINDS[selected[0]];
                getSharedPreferences("global_shuffle",0).edit().putString("scope",scope).apply();
                shuffleGlobal(scope,true);
            })
            .setPositiveButton(R.string.global_shuffle_start,(choice,which)->{
                String scope=GLOBAL_SHUFFLE_KINDS[selected[0]];
                getSharedPreferences("global_shuffle",0).edit().putString("scope",scope).apply();
                shuffleGlobal(scope);
            }).create();
        dialog.show();MediaStyle.sheet(dialog);
    }
    private void shuffleGlobal(String kindScope){shuffleGlobal(kindScope,false);}
    private void shuffleGlobal(String kindScope,boolean ordered){
        final Api client=api;if(client==null)return;
        final String scope="/api/works"+(kindScope.isEmpty()?"":"?kind="+kindScope);
        shuffleQueue(client,scope,0,true,ordered);
    }
    void shuffle() {
        final Api client=api;if(client==null)return;
        shuffleQueue(client,listPath(),browseLibraryScope(),false);
    }
    private void shuffleQueue(Api client,String scope,long libraryScope,boolean global){
        shuffleQueue(client,scope,libraryScope,global,false);
    }
    private void shuffleQueue(Api client,String scope,long libraryScope,boolean global,boolean ordered){
        if(client!=api)return;
        final int attempt=++shuffleRequest;
        if(shuffleRequests==null)shuffleRequests=new ShuffleRequest(this);
        shuffleRequests.start(client,scope,ordered,result->{
            if(client!=api||attempt!=shuffleRequest)return;
            JSONArray ids=result.getJSONArray("ids");if(ids.length()==0){
                android.content.Context themed=new android.view.ContextThemeWrapper(this,R.style.LumenNativeActionsDark);
                com.google.android.material.snackbar.Snackbar notice=com.google.android.material.snackbar.Snackbar.make(themed,root,getString(global?R.string.global_shuffle_empty:R.string.shuffle_list_empty),com.google.android.material.snackbar.Snackbar.LENGTH_LONG);notice.getView().setTag("shuffleEmpty");notice.show();return;
            }
            getSharedPreferences("queue",0).edit().putString("ids",ids.toString()).putInt("index",0).putLong("media_library_id",libraryScope).apply();
            Intent intent=new Intent(this,PlayerActivity.class);intent.putExtra("work_id",ids.getLong(0));intent.putExtra("queue",true);intent.putExtra("media_library_id",libraryScope);startActivity(intent);
        },error->{
            if(client!=api||attempt!=shuffleRequest)return;
            boolean unsupported=error instanceof Api.StatusException&&((Api.StatusException)error).status==404;
            String reason=error instanceof java.net.SocketTimeoutException?getString(R.string.shuffle_timeout):error instanceof org.json.JSONException?getString(R.string.global_shuffle_invalid_response):error instanceof java.io.IOException&&!(error instanceof Api.StatusException)?getString(R.string.shuffle_connection_failed):error.getMessage();
            String explanation=ordered&&error instanceof Api.StatusException status&&(status.status==400||status.status==404)?"请更新电脑端后重试顺序播放。":unsupported?getString(global?R.string.global_shuffle_update_required:R.string.shuffle_list_update_required):getString(global?R.string.global_shuffle_failed:R.string.shuffle_list_failed,reason);
            showDialog(new AlertDialog.Builder(this).setTitle(ordered?"顺序播放失败":getString(global?R.string.global_shuffle_failed_title:R.string.shuffle_list_failed_title)).setMessage(explanation)
                .setPositiveButton(R.string.shuffle_retry,(dialog,which)->shuffleQueue(client,scope,libraryScope,global,ordered)).setNegativeButton(R.string.global_shuffle_close,null));
        });
    }
    private String statsValue(JSONObject stats,String key){return stats.has(key)&&!stats.isNull(key)?Long.toString(stats.optLong(key)):"—";}
    private void showStats() {
        LinearLayout page=utility("stats","观影统计");page.addView(BiliMainUi.settingsRow(this,"与电脑共享观影记录","remote",()->message("观看记录由当前电脑媒体库提供")));TextView loading=text("正在读取观看记录…",14,MUTED);page.addView(loading);
        request(()->api.get("/api/stats"),stats->{page.removeView(loading);page.addView(BiliMainUi.metric(this,stats.has("seconds")?String.format(java.util.Locale.ROOT,"%.1f 小时",stats.optDouble("seconds")/3600):"—","累计实际观看","phone_queue"));
            String[] values={statsValue(stats,"valid"),statsValue(stats,"sessions"),statsValue(stats,"movies"),statsValue(stats,"series")};String[] labels={"有效播放","播放会话","部电影","部剧集"},icons={"play","smart_playlist","library","remote"};for(int row=0;row<2;row++){LinearLayout pair=MediaStyle.row(this);pair.setPadding(0,dp(12),0,0);for(int col=0;col<2;col++){int index=row*2+col;pair.addView(BiliMainUi.metric(this,values[index],labels[index],icons[index]),new LinearLayout.LayoutParams(0,-2,1));}page.addView(pair);}page.addView(BiliMainUi.section(this,"说明"));LinearLayout explanation=BiliMainUi.group(this);explanation.addView(BiliMainUi.settingsRow(this,"有效播放须严格超过 600 秒","check",()->message("累计观看时长严格超过 600 秒才计为有效播放")));explanation.addView(BiliMainUi.settingsRow(this,"观看记录来自实际播放","statistics",()->message("统计来自实际播放会话，不按标记状态推算")));page.addView(BiliMainUi.groupCard(this,explanation));page.addView(BiliMainUi.settingsRow(this,"详细统计","statistics",()->{try{showDialog(new AlertDialog.Builder(this).setTitle("详细统计").setMessage(stats.toString(2)).setPositiveButton("关闭",null));}catch(Exception error){message(error.getMessage());}}));
        },error->{loading.setText("读取失败："+error);page.addView(button("重试",this::showStats));});
    }
}
