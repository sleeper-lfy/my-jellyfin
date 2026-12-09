package net.lumen.media;

import org.json.JSONArray;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Locale;
import java.util.function.BooleanSupplier;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Public GitHub requests use no media-server credentials; APKs stream to bounded disk files. */
final class GitHubUpdates {
    static final String REPO="sleeper-lfy/my-jellyfin";
    static final String RELEASE="https://api.github.com/repos/"+REPO+"/releases?per_page=20";
    static final String RELEASES="https://github.com/"+REPO+"/releases";
    static final String TARGET="https://raw.githubusercontent.com/"+REPO+"/main/target/";
    private static final String APK="Lumen-android-debug.apk";
    private static final Pattern RELEASE_TAG=Pattern.compile("v([0-9]{1,6}\\.[0-9]{1,6}\\.[0-9]{1,6})(?:-preview\\.([1-9][0-9]{0,5}))?");
    private static final Transport SYSTEM_NETWORK=new Transport(null);
    static final long MAX_APK=256L*1024*1024;
    interface Fetcher {byte[] get(String url,int limit)throws Exception;}
    interface Sizer {long size(String url)throws Exception;}
    interface Progress {void update(long done,long total);}
    static final class Candidate {
        final String version,url,sha256,notes,source;final long code,size;
        Candidate(String version,long code,String url,long size,String hash,String notes,String source)throws Exception{
            if(!version.matches("[0-9]{1,6}\\.[0-9]{1,6}\\.[0-9]{1,6}")||size<=0||size>MAX_APK||!hash.matches("[0-9a-fA-F]{64}"))throw new IOException("更新信息格式无效或缺少 SHA-256 校验值");
            validateUrl(url);this.version=version;this.code=code;this.url=url;this.size=size;sha256=hash.toLowerCase(Locale.ROOT);this.notes=notes.length()>2500?notes.substring(0,2500):notes;this.source=source;
        }
    }
    static String releasePage(Candidate candidate){
        if(candidate!=null){
            URI uri=URI.create(candidate.url);String prefix="/"+REPO+"/releases/download/";
            if("github.com".equals(uri.getHost())&&uri.getRawPath().startsWith(prefix)){
                String path=uri.getRawPath().substring(prefix.length());int end=path.indexOf('/');
                if(end>0)return RELEASES+"/tag/"+path.substring(0,end);
            }
        }
        return RELEASES;
    }
    static int compare(String left,String right){
        String[] a=left.replaceFirst("^v","").split("\\."),b=right.replaceFirst("^v","").split("\\.");
        try{for(int i=0;i<Math.max(a.length,b.length);i++){int value=Long.compare(i<a.length?Long.parseLong(a[i]):0,i<b.length?Long.parseLong(b[i]):0);if(value!=0)return value;}}catch(NumberFormatException ignored){return -1;}return 0;
    }
    static Candidate check(String installed,long installedCode,Fetcher fetch)throws Exception{
        return check(installed,installedCode,fetch,SYSTEM_NETWORK::size);
    }
    private record PublishedRelease(String tag,String version,int preview,JSONObject metadata){}

    static Candidate check(String installed,long installedCode,Fetcher fetch,Sizer sizer)throws Exception{
        JSONArray releases;
        try{
            releases=new JSONArray(new String(fetch.get(RELEASE,1024*1024),StandardCharsets.UTF_8));
        }catch(Exception failure){
            if(Thread.currentThread().isInterrupted())throw failure;
            try{return checkTarget(installed,installedCode,fetch);}
            catch(Exception backupFailure){throw new IOException("无法读取 GitHub 更新信息，发布列表和备用清单均不可用",failure);}
        }
        ArrayList<PublishedRelease> newer=new ArrayList<>();
        for(int i=0;i<releases.length();i++){
            JSONObject release=releases.optJSONObject(i);
            if(release==null||release.optBoolean("draft"))continue;
            String tag=release.optString("tag_name");
            Matcher match=RELEASE_TAG.matcher(tag);
            if(!match.matches()||compare(match.group(1),installed)<=0)continue;
            int preview=match.group(2)==null?0:Integer.parseInt(match.group(2));
            if((preview>0)==release.optBoolean("prerelease"))newer.add(new PublishedRelease(tag,match.group(1),preview,release));
        }
        newer.sort((left,right)->{
            int stable=Boolean.compare(right.preview==0,left.preview==0);
            if(stable!=0)return stable;
            int version=compare(right.version,left.version);
            return version!=0?version:Integer.compare(right.preview,left.preview);
        });
        Exception incomplete=null;
        for(PublishedRelease release:newer){
            try{
                Candidate candidate=releaseCandidate(release,fetch,sizer);
                if(candidate!=null)return candidate;
            }catch(Exception failure){
                if(Thread.currentThread().isInterrupted())throw failure;
                incomplete=failure;
            }
        }
        if(incomplete!=null)throw new IOException("已找到新版，但 Android 安装包的下载地址或校验信息不可用",incomplete);
        return null;
    }

    private static Candidate releaseCandidate(PublishedRelease release,Fetcher fetch,Sizer sizer)throws Exception{
        JSONArray assets=release.metadata.optJSONArray("assets");
        if(assets==null)return null;
        JSONObject apk=null,checksum=null;
        for(int i=0;i<assets.length();i++){
            JSONObject asset=assets.optJSONObject(i);
            if(asset==null)continue;
            String name=asset.optString("name");
            if(APK.equals(name))apk=asset;
            else if((APK+".sha256").equals(name))checksum=asset;
        }
        if(apk==null)return null;
        String url=RELEASES+"/download/"+release.tag+"/"+APK;
        if(!url.equals(apk.optString("browser_download_url")))throw new IOException("安装包地址与发布标签不符");
        String hash=apk.optString("digest").replaceFirst("^sha256:","");
        if(!hash.matches("[0-9a-fA-F]{64}")&&checksum!=null&& (url+".sha256").equals(checksum.optString("browser_download_url"))){
            hash=new String(fetch.get(url+".sha256",4096),StandardCharsets.UTF_8).replaceFirst("^\uFEFF","").trim().split("\\s+")[0];
        }
        if(!hash.matches("[0-9a-fA-F]{64}"))throw new IOException("缺少可信的安装包校验值");
        long size=apk.optLong("size",0);
        if(size<=0)size=sizer.size(url);
        return new Candidate(release.version,-1,url,size,hash,release.metadata.optString("body"),release.preview>0?"GitHub 预发布":"GitHub Releases");
    }

    private static Candidate checkTarget(String installed,long installedCode,Fetcher fetch)throws Exception{
        JSONObject target=new JSONObject(new String(fetch.get(TARGET+"android-build.json",64*1024),StandardCharsets.UTF_8));
        String version=target.getString("version");long code=target.getLong("version_code");
        Candidate candidate=new Candidate(version,code,TARGET+APK,target.getLong("bytes"),target.getString("sha256"),"仓库 target 中经过打包验证的 Android 安装包。","GitHub target");
        return code>installedCode&&compare(version,installed)>=0?candidate:null;
    }
    static void validateUrl(String value)throws Exception{
        URI uri=new URI(value);String host=uri.getHost();
        // Validate each hop to the GitHub Release attachment CDN.
        boolean allowed=host!=null&&(host.equals("github.com")||host.equals("api.github.com")||host.equals("raw.githubusercontent.com")||host.equals("release-assets.githubusercontent.com")||host.equals("objects.githubusercontent.com")||host.equals("github-releases.githubusercontent.com"));
        if(!"https".equalsIgnoreCase(uri.getScheme())||uri.getRawUserInfo()!=null||uri.getFragment()!=null||uri.getPort()!=-1&&uri.getPort()!=443||!allowed)throw new IOException("更新地址必须来自 GitHub HTTPS");
    }
    static Transport transport(String setting)throws IOException{
        String address=setting.trim();
        if(address.isEmpty())return SYSTEM_NETWORK;
        if(!address.contains("://"))address="http://"+address;
        String error="请输入无需认证的 HTTP 或 SOCKS5 代理地址，例如 http://127.0.0.1:7890。";
        try{
            URI uri=new URI(address);
            String scheme=uri.getScheme();
            Proxy.Type type=scheme==null?null:switch(scheme.toLowerCase(Locale.ROOT)){
                case "http"->Proxy.Type.HTTP;
                case "socks5","socks5h"->Proxy.Type.SOCKS;
                default->null;
            };
            if(type==null||uri.getHost()==null||uri.getPort()<1||uri.getPort()>65535||uri.getRawUserInfo()!=null
                ||uri.getRawQuery()!=null||uri.getRawFragment()!=null
                ||!uri.getRawPath().isEmpty()&&!"/".equals(uri.getRawPath()))throw new IOException(error);
            return new Transport(new Proxy(type,InetSocketAddress.createUnresolved(uri.getHost(),uri.getPort())));
        }catch(URISyntaxException|IllegalArgumentException invalid){throw new IOException(error);}
    }

    /** A proxy is applied to this updater's connections, including every redirected request. */
    static final class Transport {
        private final Proxy proxy;
        private Transport(Proxy proxy){this.proxy=proxy;}

        private HttpURLConnection open(String value)throws Exception{
            validateUrl(value);
            Proxy route=null;
            if(proxy!=null){
                InetSocketAddress address=(InetSocketAddress)proxy.address();
                route=new Proxy(proxy.type(),new InetSocketAddress(address.getHostString(),address.getPort()));
            }
            for(int redirects=0;redirects<6;redirects++){
                validateUrl(value);
                URL url=new URL(value);
                HttpURLConnection connection=(HttpURLConnection)(route==null?url.openConnection():url.openConnection(route));
                connection.setInstanceFollowRedirects(false);connection.setConnectTimeout(15000);connection.setReadTimeout(20000);
                connection.setRequestProperty("User-Agent","Lumen-Android-Updater");connection.setRequestProperty("Accept-Encoding","identity");
                int status;
                try{status=connection.getResponseCode();}catch(Exception error){connection.disconnect();throw error;}
                if(status>=300&&status<400){
                    String next=connection.getHeaderField("Location");connection.disconnect();
                    if(next==null)throw new IOException("GitHub 重定向无效");
                    value=new URI(value).resolve(next).toString();continue;
                }
                if(status!=200){connection.disconnect();throw new IOException("GitHub HTTP "+status);}
                return connection;
            }
            throw new IOException("GitHub 重定向次数过多");
        }

        long size(String url)throws Exception{
            // Resolve size from the response when release metadata omits it.
            HttpURLConnection connection=open(url);
            try{long length=connection.getContentLengthLong();if(length<=0)throw new IOException("无法确认安装包大小");return length;}finally{connection.disconnect();}
        }
        byte[] fetch(String url,int limit)throws Exception{
            HttpURLConnection connection=open(url);
            try(InputStream input=connection.getInputStream();ByteArrayOutputStream output=new ByteArrayOutputStream()){
                byte[] buffer=new byte[8192];int count;while((count=input.read(buffer))!=-1){if(output.size()+count>limit)throw new IOException("更新信息过大");output.write(buffer,0,count);}return output.toByteArray();
            }finally{connection.disconnect();}
        }
        File download(Candidate candidate,File directory,Progress progress,BooleanSupplier cancelled)throws Exception{
            HttpURLConnection connection=open(candidate.url);
            try(InputStream input=connection.getInputStream()){long size=connection.getContentLengthLong();if(size>=0&&size!=candidate.size)throw new IOException("安装包大小与更新信息不符，请重新检查更新");return save(candidate,directory,input,progress,cancelled);}finally{connection.disconnect();}
        }
    }
    static File save(Candidate candidate,File directory,InputStream input,Progress progress,BooleanSupplier cancelled)throws Exception{
        if(!directory.isDirectory()&&!directory.mkdirs())throw new IOException("无法创建更新缓存目录");
        File temporary=File.createTempFile("update-",".part",directory),target=new File(directory,"Lumen-update.apk");long total=0,last=0;MessageDigest digest=MessageDigest.getInstance("SHA-256");
        try{
            try(FileOutputStream output=new FileOutputStream(temporary)){
                byte[] buffer=new byte[64*1024];int count;
                while((count=input.read(buffer))!=-1){if(cancelled.getAsBoolean()||Thread.currentThread().isInterrupted())throw new InterruptedIOException("下载已取消");total+=count;if(total>candidate.size||total>MAX_APK)throw new IOException("安装包大小异常");output.write(buffer,0,count);digest.update(buffer,0,count);long now=System.nanoTime();if(now-last>200_000_000L){progress.update(total,candidate.size);last=now;}}
                output.getFD().sync();
            }
            if(cancelled.getAsBoolean())throw new InterruptedIOException("下载已取消");
            if(total!=candidate.size||!hex(digest.digest()).equals(candidate.sha256))throw new IOException("安装包校验失败，请重新检查更新");
            Files.move(temporary.toPath(),target.toPath(),StandardCopyOption.REPLACE_EXISTING);progress.update(total,candidate.size);return target;
        }finally{Files.deleteIfExists(temporary.toPath());}
    }
    static String hex(byte[] bytes){StringBuilder result=new StringBuilder();for(byte value:bytes)result.append(String.format(Locale.ROOT,"%02x",value&255));return result.toString();}
}
