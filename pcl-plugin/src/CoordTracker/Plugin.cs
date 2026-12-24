using System;
using System.Drawing;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows.Input;
using HarmonyLib;
using PclHarmony;

namespace CoordTracker
{
    /// <summary>
    /// Entry point loaded by PclHarmony from &lt;PCL exe dir&gt;\plugins\CoordTracker.dll.
    /// 百宝箱 "今日人品" (Jrrp) -> opens the config window.
    /// 百宝箱 "千万别点" (BtnClick) -> toggles coordinate capture.
    /// </summary>
    public sealed class Plugin : IPlugin
    {
        public string Name { get { return "Pcl.CoordTracker"; } }

        public void Load(Harmony harmony, Assembly target)
        {
            Type page = target.GetType("PCL.PageOtherTest", true);
            if (page == null) throw new InvalidOperationException("PCL.PageOtherTest not found");

            // 1) 今日人品: Jrrp() -> open config GUI.
            MethodInfo jrrp = page.GetMethod("Jrrp", BindingFlags.Public | BindingFlags.Static,
                null, Type.EmptyTypes, null);
            if (jrrp == null) throw new InvalidOperationException("PCL.PageOtherTest.Jrrp not found");
            MethodInfo jrrpPrefix = typeof(Plugin).GetMethod("JrrpPrefix", BindingFlags.NonPublic | BindingFlags.Static);
            harmony.Patch(jrrp, prefix: new HarmonyMethod(jrrpPrefix), postfix: null, transpiler: null);
            Log("patched PageOtherTest.Jrrp");

            // 2) 千万别点: replace the Click handler that the BtnClick property setter attaches.
            //    The click handler itself (BtnClick_Click) contains VB exception handlers that
            //    Harmony cannot patch safely, so we patch the simple property setter instead.
            PropertyInfo btnProp = page.GetProperty("BtnClick",
                BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
            MethodInfo btnSetter = btnProp == null ? null : btnProp.GetSetMethod(true);
            if (btnSetter == null) throw new InvalidOperationException("PCL.PageOtherTest.BtnClick setter not found");
            MethodInfo setterPostfix = typeof(Plugin).GetMethod("BtnClickSetterPostfix",
                BindingFlags.NonPublic | BindingFlags.Static);
            harmony.Patch(btnSetter, prefix: null, postfix: new HarmonyMethod(setterPostfix), transpiler: null);
            Log("patched PageOtherTest.BtnClick setter");

            Log("plugin ready (PCL " + target.GetName().Version + ")");
            RunSelfTests();

            // Optional headless autostart (used for testing / unattended setups):
            // set PCLCOORD_AUTOSTART=1 to start tracking from the saved active profile.
            string autostart = Environment.GetEnvironmentVariable("PCLCOORD_AUTOSTART");
            if (autostart == "1")
            {
                new Thread(delegate ()
                {
                    Thread.Sleep(2500);
                    try { Tracker.Toggle(null); }
                    catch (Exception ex) { Log("autostart failed: " + ex); }
                }) { IsBackground = true }.Start();
            }
        }

        /// <summary>Jrrp() is now the "open configuration" action; title stays 今日人品.</summary>
        private static bool JrrpPrefix()
        {
            try
            {
                ConfigWindow.ShowOrActivate();
            }
            catch (Exception ex)
            {
                Log("open config failed: " + ex);
            }
            return false; // skip original luck-number dialog
        }

        private static void BtnClickSetterPostfix(object __instance, object[] __args)
        {
            try
            {
                // Use __args (positional) instead of the argument name: 2.99 (VB.NET) calls
                // the setter parameter "WithEventsValue", older builds call it "value".
                object value = (__args != null && __args.Length > 0) ? __args[0] : null;
                if (value == null || __instance == null) return;
                EventInfo ev = value.GetType().GetEvent("Click", BindingFlags.Public | BindingFlags.Instance);
                if (ev == null)
                {
                    Log("BtnClick setter: Click event not found");
                    return;
                }

                // Remove the original BtnClick_Click handler.
                MethodInfo original = __instance.GetType().GetMethod("BtnClick_Click",
                    BindingFlags.Instance | BindingFlags.NonPublic);
                if (original != null)
                {
                    Delegate origDelegate = Delegate.CreateDelegate(ev.EventHandlerType, __instance, original, false);
                    if (origDelegate != null) ev.RemoveEventHandler(value, origDelegate);
                }

                // Add ours (remove first so repeated setter calls stay idempotent).
                MethodInfo hook = typeof(Plugin).GetMethod("OnBtnClick",
                    BindingFlags.NonPublic | BindingFlags.Static);
                Delegate hookDelegate = Delegate.CreateDelegate(ev.EventHandlerType, hook, false);
                if (hookDelegate == null)
                {
                    Log("BtnClick setter: could not bind OnBtnClick delegate");
                    return;
                }
                ev.RemoveEventHandler(value, hookDelegate);
                ev.AddEventHandler(value, hookDelegate);
            }
            catch (Exception ex)
            {
                Log("BtnClick setter postfix failed: " + ex);
            }
        }

        private static void OnBtnClick(object sender, MouseButtonEventArgs e)
        {
            try
            {
                Tracker.Toggle(sender);
            }
            catch (Exception ex)
            {
                Log("toggle failed: " + ex);
            }
        }

        private static void RunSelfTests()
        {
            string png = Environment.GetEnvironmentVariable("PCLCOORD_OCR_TEST");
            if (!string.IsNullOrEmpty(png) && File.Exists(png))
            {
                new Thread(delegate ()
                {
                    try
                    {
                        using (var bmp = new Bitmap(png))
                        {
                            int x, y, z;
                            string raw;
                            bool ok = Ocr.TryRead(bmp, out x, out y, out z, out raw);
                            Log("OCR selftest(" + png + ") => " + ok + " " + x + "," + y + "," + z + " raw=" + raw);
                        }
                    }
                    catch (Exception ex)
                    {
                        Log("OCR selftest failed: " + ex);
                    }
                }) { IsBackground = true }.Start();
            }

            string rect = Environment.GetEnvironmentVariable("PCLCOORD_CAPTURE_TEST");
            if (!string.IsNullOrEmpty(rect))
            {
                new Thread(delegate ()
                {
                    Thread.Sleep(4000);
                    try
                    {
                        string[] parts = rect.Split(',');
                        if (parts.Length == 4)
                        {
                            var region = new RegionInfo
                            {
                                X = int.Parse(parts[0].Trim()), Y = int.Parse(parts[1].Trim()),
                                W = int.Parse(parts[2].Trim()), H = int.Parse(parts[3].Trim())
                            };
                            using (Bitmap bmp = ScreenCapture.Capture(region))
                            {
                                int x, y, z;
                                string raw;
                                bool ok = Ocr.TryRead(bmp, out x, out y, out z, out raw);
                                Log("capture selftest(" + region + ") => " + ok + " " + x + "," + y + "," + z + " raw=" + raw + " bmp=" + bmp.Width + "x" + bmp.Height);
                            }
                        }
                    }
                    catch (Exception ex)
                    {
                        Log("capture selftest failed: " + ex);
                    }
                }) { IsBackground = true }.Start();
            }
        }

        internal static void Log(string message)
        {
            try
            {
                PluginApi.Log("[CoordTracker] " + message);
            }
            catch
            {
            }
        }
    }
}
