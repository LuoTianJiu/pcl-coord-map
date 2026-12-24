using System;
using System.Drawing;
using System.Drawing.Imaging;

namespace CoordTracker
{
    internal static class ScreenCapture
    {
        public static Bitmap Capture(RegionInfo region)
        {
            if (region == null || !region.IsValid)
                throw new ArgumentException("invalid capture region");

            var bmp = new Bitmap(region.W, region.H, PixelFormat.Format32bppArgb);
            using (Graphics g = Graphics.FromImage(bmp))
            {
                g.CopyFromScreen(region.X, region.Y, 0, 0, new Size(region.W, region.H),
                    CopyPixelOperation.SourceCopy);
            }
            return bmp;
        }
    }
}
