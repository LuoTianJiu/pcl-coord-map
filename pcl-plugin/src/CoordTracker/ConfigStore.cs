using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;

namespace CoordTracker
{
    [DataContract]
    internal sealed class RegionInfo
    {
        [DataMember(Name = "x", Order = 0)] public int X;
        [DataMember(Name = "y", Order = 1)] public int Y;
        [DataMember(Name = "w", Order = 2)] public int W;
        [DataMember(Name = "h", Order = 3)] public int H;

        public bool IsValid { get { return W >= 5 && H >= 5; } }

        public override string ToString()
        {
            return "(" + X + ", " + Y + ")  " + W + " x " + H;
        }
    }

    [DataContract]
    internal sealed class Profile
    {
        [DataMember(Name = "name", Order = 0)] public string Name = "";
        [DataMember(Name = "user_id", Order = 1)] public string UserId = "";
        [DataMember(Name = "region", Order = 2)] public RegionInfo Region;

        public bool IsComplete
        {
            get
            {
                return !string.IsNullOrWhiteSpace(UserId) && Region != null && Region.IsValid;
            }
        }
    }

    [DataContract]
    internal sealed class AppConfig
    {
        public const string DefaultServer = "http://120.46.205.192:44566";

        [DataMember(Name = "active", Order = 0)] public string Active = "";
        [DataMember(Name = "server", Order = 1)] public string Server = DefaultServer;
        [DataMember(Name = "profiles", Order = 2)] public List<Profile> Profiles = new List<Profile>();
        // Capture/OCR/upload interval in milliseconds (100..60000, default 1000).
        [DataMember(Name = "capture_interval_ms", Order = 3)] public int CaptureIntervalMs = 1000;
    }

    internal static class ConfigStore
    {
        // Configs live in <PCL exe dir>\PCL\PCL\coord-track.json (as requested: PCL\PCL).
        public static string DataDir
        {
            get
            {
                return Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "PCL", "PCL");
            }
        }

        public static string ConfigPath
        {
            get { return Path.Combine(DataDir, "coord-track.json"); }
        }

        public static AppConfig Load()
        {
            try
            {
                if (File.Exists(ConfigPath))
                {
                    byte[] bytes = File.ReadAllBytes(ConfigPath);
                    if (bytes.Length > 0)
                    {
                        var ser = new DataContractJsonSerializer(typeof(AppConfig));
                        using (var ms = new MemoryStream(bytes))
                        {
                            var cfg = (AppConfig)ser.ReadObject(ms) ?? new AppConfig();
                            if (cfg.Profiles == null) cfg.Profiles = new List<Profile>();
                            if (string.IsNullOrWhiteSpace(cfg.Server)) cfg.Server = AppConfig.DefaultServer;
                            cfg.CaptureIntervalMs = ClampInterval(cfg.CaptureIntervalMs);
                            return cfg;
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                Plugin.Log("config load failed, using defaults: " + ex.Message);
            }
            return new AppConfig();
        }

        public static int ClampInterval(int value)
        {
            if (value <= 0) return 1000;   // missing / unset field
            if (value < 100) return 100;
            if (value > 60000) return 60000;
            return value;
        }

        public static void Save(AppConfig config)
        {
            Directory.CreateDirectory(DataDir);
            var ser = new DataContractJsonSerializer(typeof(AppConfig));
            string text;
            using (var ms = new MemoryStream())
            {
                ser.WriteObject(ms, config);
                text = Encoding.UTF8.GetString(ms.ToArray());
            }
            string tmp = ConfigPath + ".tmp";
            File.WriteAllText(tmp, text, new UTF8Encoding(false));
            if (File.Exists(ConfigPath))
            {
                try
                {
                    File.Replace(tmp, ConfigPath, null);
                    return;
                }
                catch
                {
                    // fall through to overwrite
                }
            }
            File.Copy(tmp, ConfigPath, true);
            try { File.Delete(tmp); } catch { }
        }

        public static Profile GetActive(AppConfig config)
        {
            if (config == null || config.Profiles == null) return null;
            for (int i = 0; i < config.Profiles.Count; i++)
            {
                Profile p = config.Profiles[i];
                if (p != null && string.Equals(p.Name, config.Active, StringComparison.Ordinal))
                    return p;
            }
            return config.Profiles.Count > 0 ? config.Profiles[0] : null;
        }

        public static string ResolveServer(AppConfig config)
        {
            string s = config == null ? null : config.Server;
            if (string.IsNullOrWhiteSpace(s)) s = AppConfig.DefaultServer;
            s = s.Trim();
            if (!s.StartsWith("http://", StringComparison.OrdinalIgnoreCase) &&
                !s.StartsWith("https://", StringComparison.OrdinalIgnoreCase))
            {
                s = "http://" + s;
            }
            return s.TrimEnd('/');
        }
    }
}
