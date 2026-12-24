using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace CoordTracker
{
    internal static class ConfigWindow
    {
        private static Window _window;
        private static ComboBox _combo;
        private static TextBox _nameBox;
        private static TextBox _uidBox;
        private static TextBlock _regionText;
        private static TextBlock _statusText;
        private static RegionInfo _region;
        private static AppConfig _config;
        private static bool _filling;

        private static readonly Brush BgBrush = new SolidColorBrush(Color.FromRgb(0xF7, 0xF8, 0xFA));
        private static readonly Brush TextBrush = new SolidColorBrush(Color.FromRgb(0x22, 0x26, 0x2B));
        private static readonly Brush MutedBrush = new SolidColorBrush(Color.FromRgb(0x6B, 0x72, 0x80));
        private static readonly Brush PrimaryBrush = new SolidColorBrush(Color.FromRgb(0x2D, 0x6B, 0xD8));

        public static void ShowOrActivate()
        {
            try
            {
                Application app = Application.Current;
                if (app == null) return;
                if (!app.Dispatcher.CheckAccess())
                {
                    app.Dispatcher.BeginInvoke(new Action(ShowOrActivate));
                    return;
                }
                if (_window != null && _window.IsVisible)
                {
                    _window.Activate();
                    return;
                }
                Build();
            }
            catch (Exception ex)
            {
                Plugin.Log("config window failed: " + ex);
            }
        }

        private static void Build()
        {
            _config = ConfigStore.Load();
            _region = null;
            _filling = true;

            var window = new Window
            {
                Title = "今日人品",
                Width = 500,
                Height = 430,
                WindowStartupLocation = WindowStartupLocation.CenterScreen,
                ResizeMode = ResizeMode.NoResize,
                Background = BgBrush,
                FontFamily = new FontFamily("Microsoft YaHei UI"),
                Foreground = TextBrush
            };
            _window = window;

            var root = new StackPanel { Margin = new Thickness(20, 16, 20, 16) };

            root.Children.Add(new TextBlock
            {
                Text = "今日人品",
                FontSize = 18,
                FontWeight = FontWeights.SemiBold,
                Margin = new Thickness(0, 0, 0, 2)
            });
            root.Children.Add(new TextBlock
            {
                Text = "坐标采集配置：选好区域并保存后，点击百宝箱里的「千万别点」即可开启 / 关闭采集",
                FontSize = 12,
                Foreground = MutedBrush,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 0, 0, 14)
            });

            var form = new Grid();
            form.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(88) });
            form.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            for (int i = 0; i < 4; i++)
                form.RowDefinitions.Add(new RowDefinition { Height = new GridLength(38) });

            // Row 0: saved profiles
            AddLabel(form, 0, "已保存配置");
            var comboRow = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _combo = new ComboBox { Width = 260, Height = 28, VerticalContentAlignment = VerticalAlignment.Center };
            _combo.SelectionChanged += OnProfileSelected;
            var newBtn = MakeButton("新建配置", false, 88);
            newBtn.Click += OnNewClick;
            comboRow.Children.Add(_combo);
            comboRow.Children.Add(newBtn);
            Grid.SetRow(comboRow, 0);
            Grid.SetColumn(comboRow, 1);
            form.Children.Add(comboRow);

            // Row 1: profile name
            AddLabel(form, 1, "配置名称");
            _nameBox = new TextBox { Height = 28, VerticalContentAlignment = VerticalAlignment.Center, Padding = new Thickness(6, 0, 6, 0) };
            Grid.SetRow(_nameBox, 1);
            Grid.SetColumn(_nameBox, 1);
            form.Children.Add(_nameBox);

            // Row 2: user id
            AddLabel(form, 2, "用户 ID");
            _uidBox = new TextBox { Height = 28, VerticalContentAlignment = VerticalAlignment.Center, Padding = new Thickness(6, 0, 6, 0) };
            Grid.SetRow(_uidBox, 2);
            Grid.SetColumn(_uidBox, 1);
            form.Children.Add(_uidBox);

            // Row 3: region
            AddLabel(form, 3, "截图区域");
            var regionRow = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
            _regionText = new TextBlock
            {
                Width = 230,
                VerticalAlignment = VerticalAlignment.Center,
                Foreground = MutedBrush,
                Text = "未选择"
            };
            var pickBtn = MakeButton("选择区域", false, 88);
            pickBtn.Click += OnPickRegion;
            regionRow.Children.Add(_regionText);
            regionRow.Children.Add(pickBtn);
            Grid.SetRow(regionRow, 3);
            Grid.SetColumn(regionRow, 1);
            form.Children.Add(regionRow);

            root.Children.Add(form);

            var actions = new StackPanel
            {
                Orientation = Orientation.Horizontal,
                HorizontalAlignment = HorizontalAlignment.Right,
                Margin = new Thickness(0, 16, 0, 0)
            };
            var saveBtn = MakeButton("保存配置", true, 100);
            saveBtn.Click += OnSaveClick;
            var closeBtn = MakeButton("关闭", false, 78);
            closeBtn.Click += delegate { window.Close(); };
            actions.Children.Add(saveBtn);
            actions.Children.Add(closeBtn);
            root.Children.Add(actions);

            _statusText = new TextBlock
            {
                Foreground = MutedBrush,
                FontSize = 12,
                TextWrapping = TextWrapping.Wrap,
                Margin = new Thickness(0, 14, 0, 0),
                Text = Tracker.IsRunning ? "当前状态：采集中" : "当前状态：未开启采集"
            };
            root.Children.Add(_statusText);

            window.Content = root;
            window.Closed += delegate
            {
                _window = null;
            };

            LoadProfiles();
            _filling = false;

            window.Show();
            window.Activate();
        }

        private static void AddLabel(Grid form, int row, string text)
        {
            var label = new TextBlock
            {
                Text = text,
                VerticalAlignment = VerticalAlignment.Center,
                Foreground = TextBrush,
                FontSize = 13
            };
            Grid.SetRow(label, row);
            Grid.SetColumn(label, 0);
            form.Children.Add(label);
        }

        private static Button MakeButton(string text, bool primary, double width)
        {
            var btn = new Button
            {
                Content = text,
                Width = width,
                Height = 28,
                Margin = new Thickness(8, 0, 0, 0),
                Cursor = System.Windows.Input.Cursors.Hand,
                FontSize = 12
            };
            if (primary)
            {
                btn.Background = PrimaryBrush;
                btn.Foreground = Brushes.White;
                btn.BorderBrush = PrimaryBrush;
            }
            return btn;
        }

        private static void LoadProfiles()
        {
            _filling = true;
            _combo.Items.Clear();
            for (int i = 0; i < _config.Profiles.Count; i++)
            {
                Profile p = _config.Profiles[i];
                if (p != null && !string.IsNullOrEmpty(p.Name)) _combo.Items.Add(p.Name);
            }
            Profile active = ConfigStore.GetActive(_config);
            if (active != null && _combo.Items.Contains(active.Name))
            {
                _combo.SelectedItem = active.Name;
                ApplyProfile(active);
            }
            else if (_config.Profiles.Count == 0)
            {
                _combo.SelectedIndex = -1;
                _nameBox.Text = "默认配置";
                _uidBox.Text = "";
                _region = null;
                UpdateRegionText();
            }
            _filling = false;
        }

        private static void ApplyProfile(Profile p)
        {
            _nameBox.Text = p.Name ?? "";
            _uidBox.Text = p.UserId ?? "";
            _region = p.Region ?? null;
            UpdateRegionText();
        }

        private static void UpdateRegionText()
        {
            if (_regionText == null) return;
            if (_region != null && _region.IsValid)
                _regionText.Text = _region.ToString();
            else
                _regionText.Text = "未选择（点击右侧按钮框选）";
        }

        private static void OnProfileSelected(object sender, SelectionChangedEventArgs e)
        {
            if (_filling) return;
            string name = _combo.SelectedItem as string;
            if (string.IsNullOrEmpty(name)) return;
            for (int i = 0; i < _config.Profiles.Count; i++)
            {
                if (_config.Profiles[i] != null && _config.Profiles[i].Name == name)
                {
                    _filling = true;
                    ApplyProfile(_config.Profiles[i]);
                    _filling = false;
                    if (_statusText != null) _statusText.Text = "已载入配置：" + name;
                    return;
                }
            }
        }

        private static void OnNewClick(object sender, RoutedEventArgs e)
        {
            _filling = true;
            _combo.SelectedIndex = -1;
            _nameBox.Text = "";
            _uidBox.Text = "";
            _region = null;
            UpdateRegionText();
            if (_statusText != null) _statusText.Text = "新建配置：填写配置名称、用户 ID 并选择区域后保存";
            _filling = false;
            _nameBox.Focus();
        }

        private static void OnPickRegion(object sender, RoutedEventArgs e)
        {
            try
            {
                if (_window == null) return;
                _window.Hide();
                RegionInfo picked = RegionSelector.Select();
                _window.Show();
                _window.Activate();
                if (picked != null && picked.IsValid)
                {
                    _region = picked;
                    UpdateRegionText();
                    if (_statusText != null) _statusText.Text = "已选择区域，点击「保存配置」保存";
                }
            }
            catch (Exception ex)
            {
                Plugin.Log("pick region failed: " + ex);
                if (_window != null) { _window.Show(); _window.Activate(); }
            }
        }

        private static void OnSaveClick(object sender, RoutedEventArgs e)
        {
            string name = (_nameBox.Text ?? "").Trim();
            string uid = (_uidBox.Text ?? "").Trim();
            if (name.Length == 0)
            {
                _statusText.Text = "请填写配置名称";
                _statusText.Foreground = Brushes.Firebrick;
                return;
            }
            if (uid.Length == 0)
            {
                _statusText.Text = "请填写用户 ID";
                _statusText.Foreground = Brushes.Firebrick;
                return;
            }
            if (_region == null || !_region.IsValid)
            {
                _statusText.Text = "请先选择截图区域";
                _statusText.Foreground = Brushes.Firebrick;
                return;
            }

            try
            {
                Profile target = null;
                for (int i = 0; i < _config.Profiles.Count; i++)
                {
                    if (_config.Profiles[i] != null && _config.Profiles[i].Name == name)
                    {
                        target = _config.Profiles[i];
                        break;
                    }
                }
                if (target == null)
                {
                    target = new Profile();
                    _config.Profiles.Add(target);
                }
                target.Name = name;
                target.UserId = uid;
                target.Region = _region;
                _config.Active = name;
                ConfigStore.Save(_config);
                Tracker.RefreshButtonState();

                _filling = true;
                LoadProfiles();
                _combo.SelectedItem = name;
                _filling = false;

                _statusText.Foreground = new SolidColorBrush(Color.FromRgb(0x1E, 0x7B, 0x34));
                _statusText.Text = "已保存到 " + ConfigStore.ConfigPath;
                Plugin.Log("config saved: profile=" + name + " uid=" + uid + " region=" + _region);
            }
            catch (Exception ex)
            {
                _statusText.Foreground = Brushes.Firebrick;
                _statusText.Text = "保存失败：" + ex.Message;
                Plugin.Log("config save failed: " + ex);
            }
        }
    }
}
