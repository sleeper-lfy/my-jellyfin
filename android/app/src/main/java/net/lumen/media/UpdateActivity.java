package net.lumen.media;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.view.Gravity;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.widget.*;
import com.google.android.material.card.MaterialCardView;
import com.google.android.material.progressindicator.LinearProgressIndicator;
import net.lumen.media.ui.theme.NativeActionTokens;
import java.io.File;
import java.security.MessageDigest;
import java.util.HashSet;
import java.util.Set;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Explicit user-driven GitHub update check, bounded streaming download and system installation. */
public final class UpdateActivity extends Activity {
    private final ExecutorService network=Executors.newSingleThreadExecutor();
    GitHubUpdates.Fetcher fetcher;
    private volatile boolean cancelled=false;private boolean busy=false,pendingInstall=false;
    private TextView status,notes;private ProgressBar progress;private Button check,download,install,cancel;
    private TextView downloadState,proxyValue;private View releaseNotes;
    private LinearLayout proxyRow;
    private GitHubUpdates.Candidate candidate;private File downloaded;private PackageInfo installed;
    private int dp(int value){return Math.round(value*getResources().getDisplayMetrics().density);}
    private Button button(String value,Runnable action){Button button=MediaStyle.action(this);button.setText(value);MediaStyle.button(button,false,false,false);button.setOnClickListener(view->action.run());return button;}
    @SuppressWarnings("deprecation") static int signatureFlags(){return Build.VERSION.SDK_INT>=28?PackageManager.GET_SIGNING_CERTIFICATES:PackageManager.GET_SIGNATURES;}
    @SuppressWarnings("deprecation") static long versionCode(PackageInfo info){return Build.VERSION.SDK_INT>=28?info.getLongVersionCode():info.versionCode;}
    @SuppressWarnings("deprecation") static Set<String> certificates(PackageInfo info)throws Exception{
        Signature[] signatures=Build.VERSION.SDK_INT>=28&&info.signingInfo!=null?info.signingInfo.getApkContentsSigners():info.signatures;
        if(signatures==null||signatures.length==0)throw new Exception("无法验证安装包签名");Set<String> values=new HashSet<>();for(Signature signature:signatures)values.add(GitHubUpdates.hex(MessageDigest.getInstance("SHA-256").digest(signature.toByteArray())));return values;
    }
    static void validateArchive(PackageInfo archive,PackageInfo installed,GitHubUpdates.Candidate expected)throws Exception{
        if(archive==null||!installed.packageName.equals(archive.packageName))throw new Exception("安装包不属于 Lumen");
        if(versionCode(archive)<=versionCode(installed))throw new Exception("下载的安装包不是更高版本");
        if(!expected.version.equals(archive.versionName)||expected.code>0&&expected.code!=versionCode(archive))throw new Exception("安装包版本与更新信息不符");
        if(!certificates(installed).equals(certificates(archive)))throw new Exception("安装包签名与当前应用不同，不能覆盖安装");
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        try{installed=getPackageManager().getPackageInfo(getPackageName(),signatureFlags());}catch(Exception error){finish();return;}
        LinearLayout page=BiliAuxiliaryUi.column(this);page.setTag("updatePage");page.setPadding(dp(16),dp(8),dp(16),dp(16));page.setBackgroundColor(NativeActionTokens.background(true));page.setFitsSystemWindows(true);
        page.addView(BiliAuxiliaryUi.header(this,getString(R.string.bili_aux_update_title),this::finish));
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);LinearLayout content=BiliAuxiliaryUi.column(this);scroll.addView(content);page.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        LinearLayout identity=BiliAuxiliaryUi.column(this);identity.setGravity(Gravity.CENTER_HORIZONTAL);identity.setPadding(0,dp(24),0,dp(24));identity.setTag("updateIdentity");ImageView logo=new ImageView(this);logo.setImageResource(R.drawable.lumen_icon);logo.setContentDescription("Lumen");identity.addView(logo,new LinearLayout.LayoutParams(dp(80),dp(80)));TextView app=BiliAuxiliaryUi.text(this,"Lumen",NativeActionTokens.titleSp(),NativeActionTokens.onSurface(true));app.setTypeface(android.graphics.Typeface.DEFAULT,android.graphics.Typeface.BOLD);BiliAuxiliaryUi.add(identity,app,12);app.setGravity(Gravity.CENTER);TextView version=BiliAuxiliaryUi.supporting(this,installed.versionName);version.setGravity(Gravity.CENTER);BiliAuxiliaryUi.add(identity,version,8);content.addView(identity);
        status=BiliAuxiliaryUi.body(this,"从 GitHub Releases 和仓库 target 检查新版，不需要连接媒体服务器。");status.setTag("updateStatus");status.setGravity(Gravity.CENTER);status.setPadding(dp(8),0,dp(8),dp(16));content.addView(status);
        LinearProgressIndicator indicator=new LinearProgressIndicator(BiliAuxiliaryUi.themed(this));indicator.setIndicatorColor(NativeActionTokens.primary(true));indicator.setTrackColor(NativeActionTokens.outlineVariant(true));indicator.setMax(1000);progress=indicator;BiliAuxiliaryUi.add(content,progress,0);
        MaterialCardView information=BiliAuxiliaryUi.card(this,"updateInformation");LinearLayout info=BiliAuxiliaryUi.cardContent(information,0);TextView channel=BiliAuxiliaryUi.infoRow(info,R.drawable.design_system_library,getString(R.string.bili_aux_update_channel),"GitHub Releases");linkChannel(channel);
        BiliAuxiliaryUi.divider(info);proxyValue=BiliAuxiliaryUi.infoRow(info,R.drawable.design_system_more,"更新代理","");
        proxyRow=linkedRow(proxyValue,"updateProxy",this::configureProxy);refreshProxyRow();
        BiliAuxiliaryUi.divider(info);BiliAuxiliaryUi.infoRow(info,R.drawable.design_system_more,getString(R.string.bili_aux_update_version),installed.versionName+" · "+versionCode(installed));BiliAuxiliaryUi.divider(info);downloadState=BiliAuxiliaryUi.infoRow(info,R.drawable.design_system_tasks,getString(R.string.bili_aux_update_download_state),getString(R.string.bili_aux_update_no_download));BiliAuxiliaryUi.add(content,information,16);
        LinearLayout release=BiliAuxiliaryUi.column(this);releaseNotes=release;release.setTag("updateReleaseNotes");release.addView(BiliAuxiliaryUi.section(this,getString(R.string.bili_aux_update_notes)));MaterialCardView notesCard=BiliAuxiliaryUi.card(this,"updateNotesCard");LinearLayout notesBody=BiliAuxiliaryUi.cardContent(notesCard,12);notes=BiliAuxiliaryUi.body(this,"");notesBody.addView(notes);release.addView(notesCard);release.setVisibility(View.GONE);content.addView(release);notes.addTextChangedListener(new TextWatcher(){public void beforeTextChanged(CharSequence text,int start,int count,int after){}public void onTextChanged(CharSequence text,int start,int before,int count){releaseNotes.setVisibility(text.length()==0?View.GONE:View.VISIBLE);}public void afterTextChanged(Editable text){}});
        check=button("检查更新",this::check);download=button("下载新版 APK",this::download);install=button("安装已校验的更新",this::install);cancel=button("取消下载",()->{cancelled=true;cancel.setEnabled(false);status.setText("正在取消下载…");});
        LinearLayout actions=MediaStyle.actionColumn(this);actions.setTag("updateActions");LinearLayout.LayoutParams actionGroup=new LinearLayout.LayoutParams(-1,-2);actionGroup.setMargins(0,dp(16),0,dp(16));page.addView(actions,actionGroup);
        for(Button button:new Button[]{check,download,install,cancel})actions.addView(button);
        MediaStyle.button(check,true,false,false);MediaStyle.button(download,true,false,false);MediaStyle.button(install,true,false,false);BiliAuxiliaryUi.textAction(cancel,false);download.setEnabled(false);install.setEnabled(false);cancel.setEnabled(false);
        for(Button action:new Button[]{check,download,install,cancel})action.setLayoutParams(new LinearLayout.LayoutParams(-1,-2));
        setContentView(page);check();
    }
    private void linkChannel(TextView value){
        LinearLayout row=linkedRow(value,"updateChannel",()->{
            try{startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(GitHubUpdates.releasePage(candidate))).addCategory(Intent.CATEGORY_BROWSABLE));}
            catch(android.content.ActivityNotFoundException error){status.setText(getString(R.string.update_channel_no_browser));}
        });
        row.setContentDescription(getString(R.string.update_channel_open));
    }
    private LinearLayout linkedRow(TextView value,String tag,Runnable action){
        LinearLayout row=(LinearLayout)value.getParent();row.setTag(tag);
        value.setTextColor(NativeActionTokens.primary(true));
        ImageView arrow=BiliAuxiliaryUi.icon(row.getContext(),R.drawable.bili_chevron_right,null);LinearLayout.LayoutParams arrowParams=new LinearLayout.LayoutParams(dp(20),dp(20));arrowParams.setMarginStart(dp(8));row.addView(arrow,arrowParams);
        row.setFocusable(true);
        for(int index=0;index<row.getChildCount();index++)row.getChildAt(index).setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        android.util.TypedValue background=new android.util.TypedValue();if(row.getContext().getTheme().resolveAttribute(android.R.attr.selectableItemBackground,background,true)&&background.resourceId!=0)row.setBackgroundResource(background.resourceId);
        row.setOnClickListener(view->action.run());
        return row;
    }
    private String proxySetting(){return getSharedPreferences("updates",MODE_PRIVATE).getString("proxy","");}
    private void refreshProxyRow(){
        String proxy=proxySetting();String detail=proxy.isEmpty()?"系统默认":proxy;
        proxyValue.setText(detail);proxyRow.setContentDescription("更新代理，"+detail+"，点击配置");
    }
    private void configureProxy(){
        LinearLayout form=BiliAuxiliaryUi.column(this);form.setPadding(dp(20),dp(8),dp(20),dp(8));
        form.addView(BiliAuxiliaryUi.body(this,"用于检查版本和下载更新。支持无需认证的 HTTP 或 SOCKS5 代理，留空使用系统网络设置。"));
        EditText address=new EditText(BiliAuxiliaryUi.themed(this));address.setTag("updateProxyInput");address.setSingleLine(true);
        address.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);
        address.setContentDescription("代理地址");address.setHint("http://192.168.1.10:7890");address.setText(proxySetting());
        BiliAuxiliaryUi.add(form,address,8);
        AlertDialog dialog=new AlertDialog.Builder(this).setTitle("更新代理").setView(form)
            .setNegativeButton("取消",null).setPositiveButton("保存",null).show();
        MediaStyle.dialogActions(dialog);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view->{
            String value=address.getText().toString().trim();
            try{GitHubUpdates.transport(value);}catch(java.io.IOException error){address.setError(error.getMessage());return;}
            getSharedPreferences("updates",MODE_PRIVATE).edit().putString("proxy",value).apply();
            refreshProxyRow();dialog.dismiss();
            Toast.makeText(this,"已保存，下次检查或下载时使用。",Toast.LENGTH_SHORT).show();
        });
    }
    private void state(boolean working){busy=working;check.setEnabled(!working);download.setEnabled(!working&&candidate!=null);install.setEnabled(!working&&downloaded!=null);cancel.setEnabled(working&&candidate!=null);updatePresentation();}
    private void updatePresentation(){
        check.setVisibility(!busy||candidate==null?View.VISIBLE:View.GONE);download.setVisibility(!busy&&candidate!=null&&downloaded==null?View.VISIBLE:View.GONE);install.setVisibility(!busy&&downloaded!=null?View.VISIBLE:View.GONE);cancel.setVisibility(busy&&candidate!=null?View.VISIBLE:View.GONE);
        if(candidate==null&&downloaded==null)MediaStyle.button(check,true,false,false);else BiliAuxiliaryUi.textAction(check,false);
        progress.setVisibility(busy?View.VISIBLE:View.GONE);
        downloadState.setText(getString(downloaded!=null?R.string.bili_aux_update_download_verified:busy&&candidate!=null?R.string.bili_aux_update_downloading:cancelled?R.string.bili_aux_update_cancelled:candidate!=null?R.string.bili_aux_update_available:R.string.bili_aux_update_no_download));
    }
    private void ui(Runnable action){runOnUiThread(()->{if(!isDestroyed()&&!isFinishing())action.run();});}
    private void check(){
        if(busy)return;String proxy=proxySetting();cancelled=false;candidate=null;downloaded=null;state(true);progress.setIndeterminate(true);status.setText("正在检查 GitHub 更新…");
        network.execute(()->{try{
            GitHubUpdates.Transport transport=GitHubUpdates.transport(proxy);
            GitHubUpdates.Candidate found=GitHubUpdates.check(installed.versionName,versionCode(installed),fetcher==null?transport::fetch:fetcher,transport::size);
            ui(()->{candidate=found;progress.setIndeterminate(false);state(false);status.setText(found==null?"未发现可用的更高版本安装包。":"发现新版 "+found.version+" · "+String.format(Locale.ROOT,"%.1f MiB",found.size/1048576.0)+"\n来源："+found.source);notes.setText(found==null?"":found.notes);});
        }catch(Exception error){ui(()->{progress.setIndeterminate(false);state(false);status.setText("检查失败，可稍后重试："+error.getMessage());});}});
    }
    private void download(){
        if(busy||candidate==null)return;GitHubUpdates.Candidate selected=candidate;String proxy=proxySetting();cancelled=false;downloaded=null;state(true);progress.setIndeterminate(false);progress.setProgress(0);status.setText("正在下载 "+selected.version+"…");
        network.execute(()->{try{
            File file=GitHubUpdates.transport(proxy).download(selected,new File(getCacheDir(),"updates"),(done,total)->ui(()->{progress.setProgress((int)(done*1000/total));status.setText(String.format(Locale.ROOT,"下载 %.1f / %.1f MiB · %d%%",done/1048576.0,total/1048576.0,done*100/total));}),()->cancelled);
            try{PackageInfo archive=getPackageManager().getPackageArchiveInfo(file.getAbsolutePath(),signatureFlags());validateArchive(archive,installed,selected);}catch(Exception error){java.nio.file.Files.deleteIfExists(file.toPath());throw error;}
            ui(()->{downloaded=file;state(false);status.setText("下载完成，大小、SHA-256、包名、版本和签名已校验。点击安装后由系统确认。");});
        }catch(Exception error){ui(()->{state(false);status.setText(cancelled?"下载已取消，临时文件已清理。":"下载失败："+error.getMessage());});}});
    }
    private void install(){
        if(downloaded==null||busy)return;
        try{
            if(!getPackageManager().canRequestPackageInstalls()){
                pendingInstall=true;status.setText("请在系统页面允许 Lumen 安装应用，返回后继续安装。");startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+getPackageName())));return;
            }
            Uri uri=new Uri.Builder().scheme("content").authority(getPackageName()+".updates").appendPath("Lumen-update.apk").build();
            Intent intent=new Intent(Intent.ACTION_VIEW).setDataAndType(uri,"application/vnd.android.package-archive").addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);intent.setClipData(ClipData.newRawUri("Lumen update",uri));startActivity(intent);
        }catch(Exception error){status.setText("无法打开系统安装界面："+error.getMessage());}
    }
    @Override protected void onResume(){super.onResume();if(pendingInstall){pendingInstall=false;if(getPackageManager().canRequestPackageInstalls())install();else status.setText("尚未获得安装授权，可以授权后再次点击安装。");}}
    @Override protected void onDestroy(){cancelled=true;network.shutdownNow();super.onDestroy();}
}
