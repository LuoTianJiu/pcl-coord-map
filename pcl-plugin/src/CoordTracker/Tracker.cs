using System;
using System.Drawing;
using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Threading;
using System.Windows;

namespace CoordTracker
{
    [DataContract]
    internal sealed class PositionPayload
    {
        [DataMember(Name = "user_id", Order = 0)] public string UserId;
        [DataMember(Name = "x", Order = 1)] public int X;
        [DataMember(Name = "y", Order = 2)] public int Y;
        [DataMember(Name = "z", Order = 3)] public int Z;
        [DataMember(Name = "ts", Order = 4)] public long Ts;
        [DataMember(Name = "raw", Order = 5)] public string Raw;
        [DataMember(Name = "source", Order = 6)] public string Source = "pcl";
    }

    internal static class Tracker
    {
        private static readonly object Sync = new object();
        private static int _intervalMs = 1000;
        private static DateTime _configWriteUtc = DateTime.MinValue;
        private static readonly HttpClient Http = new HttpClient { Timeout = TimeSpan.FromSeconds(4) };
        private static volatile bool _running;
        private static Thread _worker;
        private static RegionInfo _region;
        private static string _userId;
        private static string _server;
        private static WeakReference _buttonRef;
        private static string _buttonText;
        private static int _lastLoggedSecond = -1;

        public static bool IsRunning { get { return _running; } }

        public static void Toggle(object button)
        {
            lock (Sync)
            {
                if (_running)
                {
                    StopLocked();
                    Plugin.Log("tracking stopped by user");
                    return;
                }

                AppConfig config = ConfigStore.Load();
                Profile profile = ConfigStore.GetActive(config);
                if (profile == null || !profile.IsComplete)
                {
                    Plugin.Log("toggle ignored: no saved profile/region yet, opening config");
                    ConfigWindow.ShowOrActivate();
                    return;
                }

                _userId = profile.UserId.Trim();
                _region = new RegionInfo { X = profile.Region.X, Y = profile.Region.Y, W = profile.Region.W, H = profile.Region.H };
                _server = ConfigStore.ResolveServer(config);
                _intervalMs = ConfigStore.ClampInterval(config.CaptureIntervalMs);
                try { _configWriteUtc = File.GetLastWriteTimeUtc(ConfigStore.ConfigPath); } catch { _configWriteUtc = DateTime.MinValue; }
                if (button != null)
                {
                    _buttonRef = new WeakReference(button);
                    if (_buttonText == null) _buttonText = ReadButtonText(button);
                }
                _lastLoggedSecond = -1;
                _running = true;
                _worker = new Thread(Loop) { IsBackground = true, Name = "CoordTracker.Worker" };
                _worker.Start();
                SetButtonText(true);
                Plugin.Log("tracking started: user=" + _userId + " region=" + _region + " server=" + _server + " interval=" + _intervalMs + "ms");
            }
        }

        public static void Stop()
        {
            lock (Sync) { StopLocked(); }
        }

        private static void StopLocked()
        {
            _running = false;
            _worker = null;
            SetButtonText(false);
        }

        public static void RefreshButtonState()
        {
            SetButtonText(_running);
        }

        private static void Loop()
        {
            while (_running)
            {
                int started = Environment.TickCount;
                int interval = CurrentInterval();
                try
                {
                    using (Bitmap bmp = ScreenCapture.Capture(_region))
                    {
                        int x, y, z;
                        string raw;
                        if (Ocr.TryRead(bmp, out x, out y, out z, out raw))
                        {
                            SendPosition(x, y, z, raw);
                            int now = Environment.TickCount;
                            if (_lastLoggedSecond < 0 || now - _lastLoggedSecond > 30000)
                            {
                                _lastLoggedSecond = now;
                                Plugin.Log(string.Format("OCR ok: ({0}, {1}, {2}) raw={3} -> {4}/api/position", x, y, z, raw, _server));
                            }
                        }
                    }
                }
                catch (Exception ex)
                {
                    int now = Environment.TickCount;
                    if (_lastLoggedSecond < 0 || now - _lastLoggedSecond > 30000)
                    {
                        _lastLoggedSecond = now;
                        Plugin.Log("capture/ocr loop error: " + ex.Message);
                    }
                }

                int elapsed = Environment.TickCount - started;
                int wait = interval - elapsed;
                if (wait > 0) Thread.Sleep(wait);
            }
        }

        /// <summary>Re-reads capture_interval_ms from the config file when it changes on disk.</summary>
        private static int CurrentInterval()
        {
            try
            {
                string path = ConfigStore.ConfigPath;
                if (File.Exists(path))
                {
                    DateTime wt = File.GetLastWriteTimeUtc(path);
                    if (wt != _configWriteUtc)
                    {
                        _configWriteUtc = wt;
                        AppConfig cfg = ConfigStore.Load();
                        int value = ConfigStore.ClampInterval(cfg.CaptureIntervalMs);
                        if (value != _intervalMs)
                        {
                            _intervalMs = value;
                            Plugin.Log("capture interval changed to " + _intervalMs + "ms");
                        }
                    }
                }
            }
            catch { }
            return _intervalMs;
        }

        private static void SendPosition(int x, int y, int z, string raw)
        {
            try
            {
                var payload = new PositionPayload
                {
                    UserId = _userId,
                    X = x, Y = y, Z = z,
                    Ts = (long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalMilliseconds,
                    Raw = raw
                };
                string json;
                var ser = new DataContractJsonSerializer(typeof(PositionPayload));
                using (var ms = new MemoryStream())
                {
                    ser.WriteObject(ms, payload);
                    json = Encoding.UTF8.GetString(ms.ToArray());
                }
                using (var content = new StringContent(json, Encoding.UTF8, "application/json"))
                {
                    HttpResponseMessage resp = Http.PostAsync(_server + "/api/position", content).GetAwaiter().GetResult();
                    if (!resp.IsSuccessStatusCode)
                    {
                        Plugin.Log("upload returned HTTP " + (int)resp.StatusCode);
                    }
                }
            }
            catch (Exception ex)
            {
                Plugin.Log("upload failed: " + ex.Message);
            }
        }

        private static string ReadButtonText(object button)
        {
            try
            {
                PropertyInfo p = button.GetType().GetProperty("Text", BindingFlags.Public | BindingFlags.Instance);
                if (p != null)
                {
                    string s = p.GetValue(button, null) as string;
                    return s ?? "";
                }
            }
            catch { }
            return "";
        }

        private static void SetButtonText(bool running)
        {
            try
            {
                if (_buttonRef == null) return;
                object button = _buttonRef.Target;
                if (button == null) return;
                Action apply = delegate
                {
                    try
                    {
                        PropertyInfo p = button.GetType().GetProperty("Text", BindingFlags.Public | BindingFlags.Instance);
                        if (p == null || !p.CanWrite) return;
                        string baseText = _buttonText ?? "";
                        p.SetValue(button, running ? baseText + "  ·  采集中" : baseText, null);
                    }
                    catch { }
                };
                Application app = Application.Current;
                if (app != null && !app.Dispatcher.CheckAccess())
                    app.Dispatcher.BeginInvoke(apply);
                else
                    apply();
            }
            catch { }
        }
    }
}
