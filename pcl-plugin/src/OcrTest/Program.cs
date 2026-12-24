using System;
using System.Drawing;
using System.Drawing.Imaging;

namespace CoordTracker
{
    internal static class Program
    {
        private static int Main(string[] args)
        {
            if (args.Length == 2 && args[0] == "--capture")
            {
                string[] p = args[1].Split(',');
                int rx = int.Parse(p[0]), ry = int.Parse(p[1]), rw = int.Parse(p[2]), rh = int.Parse(p[3]);
                using (var bmp = new Bitmap(rw, rh, PixelFormat.Format32bppArgb))
                {
                    using (Graphics g = Graphics.FromImage(bmp))
                    {
                        g.CopyFromScreen(rx, ry, 0, 0, new Size(rw, rh), CopyPixelOperation.SourceCopy);
                    }
                    string outPng = "capture_test.png";
                    bmp.Save(outPng, ImageFormat.Png);
                    int x, y, z;
                    string raw;
                    bool ok = Ocr.TryRead(bmp, out x, out y, out z, out raw);
                    Console.WriteLine("capture " + args[1] + " => " + ok + " " + x + "," + y + "," + z + " raw=" + raw + " saved=" + outPng);
                }
                return 0;
            }

            int fail = 0;
            foreach (string path in args)
            {
                try
                {
                    using (var bmp = new Bitmap(path))
                    {
                        int x, y, z;
                        string raw;
                        bool ok = Ocr.TryRead(bmp, out x, out y, out z, out raw);
                        Console.WriteLine(System.IO.Path.GetFileName(path) + " => " + ok + " " + x + "," + y + "," + z + " raw=" + raw);
                        if (!ok) fail++;
                    }
                }
                catch (Exception ex)
                {
                    Console.WriteLine(path + " ERROR " + ex.Message);
                    fail++;
                }
            }
            Console.WriteLine("FAIL=" + fail + "/" + args.Length);
            return fail == 0 ? 0 : 1;
        }
    }
}
