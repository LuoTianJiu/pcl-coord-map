using System;
using System.Drawing;
using System.Windows.Forms;

namespace CoordTracker
{
    internal static class RegionSelector
    {
        public static RegionInfo Select()
        {
            try
            {
                using (var form = new SelectForm())
                {
                    DialogResult result = form.ShowDialog();
                    return result == DialogResult.OK ? form.Result : null;
                }
            }
            catch (Exception ex)
            {
                Plugin.Log("region selector failed: " + ex);
                return null;
            }
        }

        private sealed class SelectForm : Form
        {
            public RegionInfo Result;
            private Point _startScreen;
            private Point _currentScreen;
            private bool _dragging;

            public SelectForm()
            {
                FormBorderStyle = FormBorderStyle.None;
                StartPosition = FormStartPosition.Manual;
                Bounds = SystemInformation.VirtualScreen;
                TopMost = true;
                ShowInTaskbar = false;
                Opacity = 0.35;
                BackColor = Color.Black;
                Cursor = Cursors.Cross;
                DoubleBuffered = true;
                KeyPreview = true;
                AutoScaleMode = AutoScaleMode.None;
                Text = "选择截图区域";
            }

            protected override void OnShown(EventArgs e)
            {
                base.OnShown(e);
                Activate();
                Focus();
            }

            protected override void OnPaint(PaintEventArgs e)
            {
                base.OnPaint(e);
                if (_dragging)
                {
                    Rectangle r = ToClientRect();
                    using (var pen = new Pen(Color.Lime, 2f))
                    {
                        e.Graphics.DrawRectangle(pen, r);
                    }
                    string label = r.Width + " x " + r.Height;
                    using (var font = new Font("Microsoft YaHei UI", 10f))
                    using (var brush = new SolidBrush(Color.Lime))
                    {
                        e.Graphics.DrawString(label, font, brush, r.X + 4, Math.Max(0, r.Y - 24));
                    }
                }
                using (var font = new Font("Microsoft YaHei UI", 12f))
                using (var brush = new SolidBrush(Color.White))
                {
                    e.Graphics.DrawString("拖动鼠标选择截图区域，按 Esc 取消", font, brush, 24, 24);
                }
            }

            private Rectangle ToScreenRect()
            {
                int x1 = Math.Min(_startScreen.X, _currentScreen.X);
                int y1 = Math.Min(_startScreen.Y, _currentScreen.Y);
                int x2 = Math.Max(_startScreen.X, _currentScreen.X);
                int y2 = Math.Max(_startScreen.Y, _currentScreen.Y);
                return new Rectangle(x1, y1, x2 - x1, y2 - y1);
            }

            private Rectangle ToClientRect()
            {
                Rectangle sr = ToScreenRect();
                Point p = PointToClient(new Point(sr.X, sr.Y));
                return new Rectangle(p.X, p.Y, sr.Width, sr.Height);
            }

            protected override void OnMouseDown(MouseEventArgs e)
            {
                base.OnMouseDown(e);
                if (e.Button != MouseButtons.Left) return;
                _startScreen = Cursor.Position;
                _currentScreen = _startScreen;
                _dragging = true;
                Invalidate();
            }

            protected override void OnMouseMove(MouseEventArgs e)
            {
                base.OnMouseMove(e);
                if (!_dragging) return;
                _currentScreen = Cursor.Position;
                Invalidate();
            }

            protected override void OnMouseUp(MouseEventArgs e)
            {
                base.OnMouseUp(e);
                if (!_dragging) return;
                _dragging = false;
                _currentScreen = Cursor.Position;
                Rectangle r = ToScreenRect();
                if (r.Width < 5 || r.Height < 5)
                {
                    DialogResult = DialogResult.Cancel;
                    Close();
                    return;
                }
                Result = new RegionInfo { X = r.X, Y = r.Y, W = r.Width, H = r.Height };
                DialogResult = DialogResult.OK;
                Close();
            }

            protected override void OnKeyDown(KeyEventArgs e)
            {
                base.OnKeyDown(e);
                if (e.KeyCode == Keys.Escape)
                {
                    DialogResult = DialogResult.Cancel;
                    Close();
                }
            }
        }
    }
}
