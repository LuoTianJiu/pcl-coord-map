using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;

namespace CoordTracker
{
    /// <summary>
    /// Digit recognizer for Minecraft coordinates.
    /// Matches the two Minecraft fonts (default ascii.png glyphs and GNU Unifont glyphs)
    /// by segmenting near-white text pixels and comparing normalized glyph shapes.
    /// </summary>
    internal static class Ocr
    {
        private const int NormHeight = 24;

        private sealed class GlyphTemplate
        {
            public char Ch;
            public bool[,] Mask;
        }

        private sealed class Component
        {
            public int X0, Y0, X1, Y1, W, H, Area;
            public bool[,] Mask;
            public double CenterY { get { return Y0 + H / 2.0; } }
        }

        private static readonly List<GlyphTemplate> DigitTemplates = new List<GlyphTemplate>();
        private static readonly Regex CoordPattern =
            new Regex(@"^(-?\d+),(-?\d+),(-?\d+)$", RegexOptions.Compiled);

        static Ocr()
        {
            AddFont(Templates.Ascii);
            AddFont(Templates.Unicode);
        }

        private static void AddFont(string[][] font)
        {
            for (int i = 0; i < 10 && i < font.Length; i++)
            {
                string[] rows = font[i];
                int h = rows.Length;
                int w = rows[0].Length;
                bool[,] m = new bool[h, w];
                for (int y = 0; y < h; y++)
                    for (int x = 0; x < w; x++)
                        m[y, x] = rows[y][x] == '#';
                DigitTemplates.Add(new GlyphTemplate
                {
                    Ch = (char)('0' + i),
                    Mask = Normalize(m, NormHeight)
                });
            }
        }

        public static bool TryRead(Bitmap source, out int x, out int y, out int z, out string raw)
        {
            x = y = z = 0;
            raw = null;
            if (source == null) return false;

            Bitmap bmp = source;
            bool converted = false;
            try
            {
                if (source.PixelFormat != PixelFormat.Format32bppArgb)
                {
                    bmp = new Bitmap(source.Width, source.Height, PixelFormat.Format32bppArgb);
                    using (Graphics g = Graphics.FromImage(bmp))
                    {
                        g.DrawImage(source, 0, 0, source.Width, source.Height);
                    }
                    converted = true;
                }

                int w = bmp.Width, h = bmp.Height;
                bool[] white = BuildWhiteMask(bmp, w, h);
                List<Component> comps = FindComponents(white, w, h);
                if (comps.Count == 0) return false;

                var tall = new List<Component>();
                foreach (var c in comps)
                    if (c.H >= 5 && c.Area >= 6) tall.Add(c);
                if (tall.Count == 0) return false;
                tall.Sort(delegate (Component a, Component b) { return a.H.CompareTo(b.H); });
                int hd = tall[tall.Count / 2].H;

                var digitLike = new List<Component>();
                int minArea = Math.Max(3, (int)(0.15 * hd * hd));
                foreach (var c in comps)
                {
                    if (c.H >= 0.65 * hd && c.Area >= minArea) digitLike.Add(c);
                }
                if (digitLike.Count == 0) return false;

                var lines = new List<List<Component>>();
                var byY = new List<Component>(digitLike);
                byY.Sort(delegate (Component a, Component b) { return a.Y0.CompareTo(b.Y0); });
                foreach (var c in byY)
                {
                    List<Component> chosen = null;
                    for (int li = 0; li < lines.Count; li++)
                    {
                        List<Component> line = lines[li];
                        double mean = 0;
                        for (int i = 0; i < line.Count; i++) mean += line[i].CenterY;
                        mean /= line.Count;
                        if (Math.Abs(c.CenterY - mean) < 0.6 * hd)
                        {
                            chosen = line;
                            break;
                        }
                    }
                    if (chosen == null)
                    {
                        chosen = new List<Component>();
                        lines.Add(chosen);
                    }
                    chosen.Add(c);
                }
                if (lines.Count == 0) return false;

                List<Component> main = lines[0];
                for (int i = 1; i < lines.Count; i++)
                    if (lines[i].Count > main.Count) main = lines[i];

                int ytop = int.MaxValue, ybot = int.MinValue, hdLine = 0;
                foreach (var c in main)
                {
                    if (c.Y0 < ytop) ytop = c.Y0;
                    if (c.Y1 > ybot) ybot = c.Y1;
                    if (c.H > hdLine) hdLine = c.H;
                }

                var lineComps = new List<Component>();
                foreach (var c in comps)
                {
                    if (c.Y1 >= ytop - 2 && c.Y0 <= ybot + 2) lineComps.Add(c);
                }
                lineComps.Sort(delegate (Component a, Component b) { return a.X0.CompareTo(b.X0); });

                var sb = new StringBuilder();
                foreach (var c in lineComps)
                {
                    if (c.H >= 0.55 * hdLine)
                    {
                        char ch;
                        sb.Append(ClassifyDigit(c.Mask, out ch) ? ch : '?');
                    }
                    else if (c.H <= 0.4 * hdLine && c.W >= 1.4 * c.H && c.W >= 0.25 * hdLine &&
                             (c.Y0 + c.Y1) / 2.0 > ytop + 0.2 * hdLine &&
                             (c.Y0 + c.Y1) / 2.0 < ytop + 0.8 * hdLine)
                    {
                        // horizontal bar in the middle of the line: minus sign
                        sb.Append('-');
                    }
                    else if (c.H <= 0.5 * hdLine && c.W <= 0.6 * hdLine && c.Y0 >= ytop + 0.5 * hdLine)
                    {
                        // small blob sitting on the baseline: comma
                        sb.Append(',');
                    }
                    else
                    {
                        sb.Append('?');
                    }
                }

                raw = sb.ToString();
                Match m = CoordPattern.Match(raw);
                if (!m.Success) return false;
                if (!int.TryParse(m.Groups[1].Value, out x)) return false;
                if (!int.TryParse(m.Groups[2].Value, out y)) return false;
                if (!int.TryParse(m.Groups[3].Value, out z)) return false;
                if (Math.Abs(x) > 30000000 || Math.Abs(z) > 30000000) return false;
                if (Math.Abs(y) > 4096) return false;
                return true;
            }
            finally
            {
                if (converted && bmp != null) bmp.Dispose();
            }
        }

        private static bool[] BuildWhiteMask(Bitmap bmp, int w, int h)
        {
            var mask = new bool[w * h];
            BitmapData data = bmp.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly,
                PixelFormat.Format32bppArgb);
            try
            {
                int stride = data.Stride;
                byte[] row = new byte[stride];
                for (int y = 0; y < h; y++)
                {
                    Marshal.Copy(IntPtr.Add(data.Scan0, y * stride), row, 0, stride);
                    int rowBase = y * w;
                    for (int x = 0; x < w; x++)
                    {
                        int b = row[x * 4 + 0];
                        int g = row[x * 4 + 1];
                        int r = row[x * 4 + 2];
                        if (r >= 180 && g >= 180 && b >= 180 &&
                            Math.Abs(r - b) <= 35 && Math.Abs(r - g) <= 35)
                        {
                            mask[rowBase + x] = true;
                        }
                    }
                }
            }
            finally
            {
                bmp.UnlockBits(data);
            }
            return mask;
        }

        private static List<Component> FindComponents(bool[] white, int w, int h)
        {
            var comps = new List<Component>();
            var visited = new bool[white.Length];
            var stack = new Stack<int>();
            for (int start = 0; start < white.Length; start++)
            {
                if (!white[start] || visited[start]) continue;
                visited[start] = true;
                stack.Push(start);
                var pixels = new List<int>();
                int x0 = int.MaxValue, y0 = int.MaxValue, x1 = -1, y1 = -1;
                while (stack.Count > 0)
                {
                    int idx = stack.Pop();
                    pixels.Add(idx);
                    int px = idx % w, py = idx / w;
                    if (px < x0) x0 = px;
                    if (px > x1) x1 = px;
                    if (py < y0) y0 = py;
                    if (py > y1) y1 = py;
                    for (int dy = -1; dy <= 1; dy++)
                    {
                        int ny = py + dy;
                        if (ny < 0 || ny >= h) continue;
                        for (int dx = -1; dx <= 1; dx++)
                        {
                            if (dx == 0 && dy == 0) continue;
                            int nx = px + dx;
                            if (nx < 0 || nx >= w) continue;
                            int ni = ny * w + nx;
                            if (white[ni] && !visited[ni])
                            {
                                visited[ni] = true;
                                stack.Push(ni);
                            }
                        }
                    }
                }
                int cw = x1 - x0 + 1, ch = y1 - y0 + 1;
                var cm = new bool[ch, cw];
                for (int i = 0; i < pixels.Count; i++)
                {
                    int idx = pixels[i];
                    cm[idx / w - y0, idx % w - x0] = true;
                }
                comps.Add(new Component
                {
                    X0 = x0, Y0 = y0, X1 = x1, Y1 = y1,
                    W = cw, H = ch, Area = pixels.Count, Mask = cm
                });
            }
            return comps;
        }

        private static bool[,] Normalize(bool[,] src, int targetH)
        {
            int h = src.GetLength(0), w = src.GetLength(1);
            int targetW = Math.Max(1, (int)Math.Round(w * (double)targetH / h));
            var dst = new bool[targetH, targetW];
            for (int y = 0; y < targetH; y++)
            {
                int sy = (int)((long)y * h / targetH);
                for (int x = 0; x < targetW; x++)
                {
                    int sx = (int)((long)x * w / targetW);
                    dst[y, x] = src[sy, sx];
                }
            }
            return dst;
        }

        private static bool ClassifyDigit(bool[,] mask, out char result)
        {
            result = '?';
            bool[,] norm = Normalize(mask, NormHeight);
            double bestScore = -1;
            char bestChar = '?';
            double otherScore = -1;
            char otherChar = '?';
            for (int i = 0; i < DigitTemplates.Count; i++)
            {
                GlyphTemplate t = DigitTemplates[i];
                double score = IoU(norm, t.Mask);
                if (score > bestScore)
                {
                    if (t.Ch != bestChar)
                    {
                        otherScore = bestScore;
                        otherChar = bestChar;
                    }
                    bestScore = score;
                    bestChar = t.Ch;
                }
                else if (t.Ch != bestChar && score > otherScore)
                {
                    otherScore = score;
                    otherChar = t.Ch;
                }
            }
            if (bestScore < 0.5) return false;
            if (otherChar != '?' && bestScore - otherScore < 0.03) return false;
            result = bestChar;
            return true;
        }

        private static double IoU(bool[,] a, bool[,] b)
        {
            int h = Math.Max(a.GetLength(0), b.GetLength(0));
            int w = Math.Max(a.GetLength(1), b.GetLength(1));
            int ah = a.GetLength(0), aw = a.GetLength(1);
            int bh = b.GetLength(0), bw = b.GetLength(1);
            double best = 0;
            for (int dx = -1; dx <= 1; dx++)
            {
                int inter = 0, union = 0;
                for (int y = 0; y < h; y++)
                {
                    for (int x = 0; x < w + 2; x++)
                    {
                        bool av = y < ah && x >= 1 && x < 1 + aw && a[y, x - 1];
                        int bx = x - (1 + dx);
                        bool bv = y < bh && bx >= 0 && bx < bw && b[y, bx];
                        if (av && bv) inter++;
                        if (av || bv) union++;
                    }
                }
                if (union > 0)
                {
                    double iou = (double)inter / union;
                    if (iou > best) best = iou;
                }
            }
            return best;
        }
    }
}
