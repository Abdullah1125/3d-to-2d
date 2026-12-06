using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using UnityEditor;
using UnityEngine;
using Debug = UnityEngine.Debug;

namespace BoneToPix.Editor
{
    /// <summary>
    /// Tools > BoneToPix: drive the Blender bake from inside Unity.
    /// Runs "python -m bonetopix &lt;command&gt; &lt;config&gt;" from the BoneToPix tool folder,
    /// streams the log, and refreshes the AssetDatabase when sprites land in Assets/.
    /// </summary>
    public class BoneToPixWindow : EditorWindow
    {
        const string PrefPython = "BoneToPix.Python";
        const string PrefTool = "BoneToPix.ToolRoot";
        const string PrefBlender = "BoneToPix.Blender";
        const string PrefConfigs = "BoneToPix.Configs";

        string python, toolRoot, blender;
        List<string> configs = new List<string>();
        int selected;

        Process proc;
        string runningCommand;
        readonly ConcurrentQueue<string> incoming = new ConcurrentQueue<string>();
        readonly List<string> log = new List<string>();
        Vector2 scroll;
        float progress;
        string progressText = "";
        volatile bool finished;
        volatile int exitCode;

        [MenuItem("Tools/BoneToPix/Pipeline Window")]
        public static void Open() => GetWindow<BoneToPixWindow>("BoneToPix");

        void OnEnable()
        {
            python = EditorPrefs.GetString(PrefPython, Application.platform == RuntimePlatform.WindowsEditor ? "python" : "python3");
            toolRoot = EditorPrefs.GetString(PrefTool, "");
            blender = EditorPrefs.GetString(PrefBlender, "");
            configs = new List<string>(EditorPrefs.GetString(PrefConfigs, "").Split(new[] { '|' }, StringSplitOptions.RemoveEmptyEntries));
            EditorApplication.update += Pump;
        }

        void OnDisable()
        {
            EditorApplication.update -= Pump;
            Save();
        }

        void Save()
        {
            EditorPrefs.SetString(PrefPython, python);
            EditorPrefs.SetString(PrefTool, toolRoot);
            EditorPrefs.SetString(PrefBlender, blender);
            EditorPrefs.SetString(PrefConfigs, string.Join("|", configs));
        }

        void OnGUI()
        {
            EditorGUILayout.LabelField("Setup", EditorStyles.boldLabel);
            using (new EditorGUILayout.HorizontalScope())
            {
                toolRoot = EditorGUILayout.TextField(new GUIContent("BoneToPix folder", "The cloned 3d-to-2d repository (contains the 'bonetopix' package)"), toolRoot);
                if (GUILayout.Button("…", GUILayout.Width(24)))
                {
                    var p = EditorUtility.OpenFolderPanel("BoneToPix folder", toolRoot, "");
                    if (!string.IsNullOrEmpty(p)) toolRoot = p;
                }
            }
            python = EditorGUILayout.TextField(new GUIContent("Python", "Python 3.10+ with numpy + pillow"), python);
            using (new EditorGUILayout.HorizontalScope())
            {
                blender = EditorGUILayout.TextField(new GUIContent("Blender (optional)", "Empty = auto-detect / [blender].executable"), blender);
                if (GUILayout.Button("…", GUILayout.Width(24)))
                {
                    var p = EditorUtility.OpenFilePanel("Blender executable", "", "");
                    if (!string.IsNullOrEmpty(p)) blender = p;
                }
            }

            EditorGUILayout.Space();
            EditorGUILayout.LabelField("Characters (bonetopix.toml)", EditorStyles.boldLabel);
            for (int i = 0; i < configs.Count; i++)
            {
                using (new EditorGUILayout.HorizontalScope())
                {
                    if (GUILayout.Toggle(selected == i, "", GUILayout.Width(18))) selected = i;
                    EditorGUILayout.LabelField(configs[i], EditorStyles.miniLabel);
                    if (GUILayout.Button("Open .blend", GUILayout.Width(80))) OpenBlend(configs[i]);
                    if (GUILayout.Button("x", GUILayout.Width(20))) { configs.RemoveAt(i); Save(); GUIUtility.ExitGUI(); }
                }
            }
            if (GUILayout.Button("Add config…"))
            {
                var p = EditorUtility.OpenFilePanel("bonetopix.toml", "", "toml");
                if (!string.IsNullOrEmpty(p) && !configs.Contains(p)) { configs.Add(p); selected = configs.Count - 1; Save(); }
            }

            EditorGUILayout.Space();
            bool busy = proc != null;
            bool hasCfg = selected >= 0 && selected < configs.Count;
            using (new EditorGUI.DisabledScope(busy || !hasCfg))
            using (new EditorGUILayout.HorizontalScope())
            {
                if (GUILayout.Button("Check")) Run("check");
                if (GUILayout.Button("Build (Render + Pixelize)", GUILayout.Height(28))) Run("build");
                if (GUILayout.Button("Pixelize only")) Run("process");
                if (GUILayout.Button("Watch")) Run("watch");
            }
            using (new EditorGUI.DisabledScope(busy || configs.Count == 0))
            {
                if (GUILayout.Button("Build ALL characters")) RunAll();
            }
            if (busy)
            {
                var r = EditorGUILayout.GetControlRect(false, 18);
                EditorGUI.ProgressBar(r, progress, $"{runningCommand}: {progressText}");
                if (GUILayout.Button("Stop")) Stop();
            }
            if (GUILayout.Button("Rebuild clips from manifests")) BoneToPixImporter.RebuildAll();

            EditorGUILayout.Space();
            EditorGUILayout.LabelField("Log", EditorStyles.boldLabel);
            scroll = EditorGUILayout.BeginScrollView(scroll, GUILayout.ExpandHeight(true));
            var sb = new StringBuilder();
            for (int i = Math.Max(0, log.Count - 400); i < log.Count; i++) sb.AppendLine(log[i]);
            EditorGUILayout.TextArea(sb.ToString(), EditorStyles.wordWrappedMiniLabel);
            EditorGUILayout.EndScrollView();

            if (GUI.changed) Save();
        }

        // ------------------------------------------------------------ process control

        readonly Queue<string> batch = new Queue<string>();

        void RunAll()
        {
            batch.Clear();
            foreach (var c in configs) batch.Enqueue(c);
            StartNext();
        }

        void StartNext()
        {
            if (batch.Count == 0) return;
            RunCommand("build", batch.Dequeue());
        }

        void Run(string cmd)
        {
            batch.Clear();
            RunCommand(cmd, configs[selected]);
        }

        void RunCommand(string cmd, string config)
        {
            if (string.IsNullOrEmpty(toolRoot) || !Directory.Exists(Path.Combine(toolRoot, "bonetopix")))
            {
                EditorUtility.DisplayDialog("BoneToPix", "Set 'BoneToPix folder' to the repository that contains the 'bonetopix' package.", "OK");
                return;
            }
            var psi = new ProcessStartInfo
            {
                FileName = python,
                Arguments = $"-u -m bonetopix {cmd} \"{config}\"",
                WorkingDirectory = toolRoot,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8,
            };
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            psi.EnvironmentVariables["PYTHONPATH"] = toolRoot;
            if (!string.IsNullOrEmpty(blender)) psi.EnvironmentVariables["BONETOPIX_BLENDER"] = blender;

            log.Add($"> {python} {psi.Arguments}");
            progress = 0; progressText = "starting";
            finished = false;
            try
            {
                proc = new Process { StartInfo = psi, EnableRaisingEvents = true };
                proc.OutputDataReceived += (_, e) => { if (e.Data != null) incoming.Enqueue(e.Data); };
                proc.ErrorDataReceived += (_, e) => { if (e.Data != null) incoming.Enqueue(e.Data); };
                proc.Exited += (_, __) => { exitCode = proc.ExitCode; finished = true; };
                proc.Start();
                proc.BeginOutputReadLine();
                proc.BeginErrorReadLine();
                runningCommand = cmd;
            }
            catch (Exception e)
            {
                log.Add("Failed to start python: " + e.Message);
                proc = null;
            }
        }

        void Stop()
        {
            try { if (proc != null && !proc.HasExited) proc.Kill(); } catch { /* already gone */ }
            batch.Clear();
        }

        void Pump()
        {
            bool repaint = false;
            while (incoming.TryDequeue(out var line))
            {
                repaint = true;
                if (line.StartsWith("BTP_PROGRESS "))
                {
                    // "BTP_PROGRESS 12/80 run/right color frame 7"
                    var parts = line.Substring(13).Split(new[] { ' ' }, 2);
                    var nums = parts[0].Split('/');
                    if (nums.Length == 2 && float.TryParse(nums[0], out var d) && float.TryParse(nums[1], out var t) && t > 0)
                        progress = d / t;
                    progressText = parts.Length > 1 ? parts[1] : "";
                    continue;
                }
                log.Add(line);
                if (line.StartsWith("BTP_ERROR")) Debug.LogError("BoneToPix: " + line.Substring(9).Trim());
                // watch mode: refresh after every rebuild
                if (line.StartsWith("BTP_DONE") || line.StartsWith("exported to Unity")) AssetDatabase.Refresh();
            }
            if (finished && proc != null)
            {
                finished = false;
                log.Add($"[{runningCommand} exited with code {exitCode}]");
                proc.Dispose();
                proc = null;
                AssetDatabase.Refresh();
                repaint = true;
                if (exitCode == 0) StartNext(); else batch.Clear();
            }
            if (repaint) { scroll.y = float.MaxValue; Repaint(); }
        }

        void OpenBlend(string config)
        {
            // Lightweight: read blend_file from the TOML without a parser.
            try
            {
                foreach (var raw in File.ReadAllLines(config))
                {
                    var line = raw.Trim();
                    if (!line.StartsWith("blend_file")) continue;
                    var val = line.Substring(line.IndexOf('=') + 1).Trim().Trim('"');
                    var path = Path.IsPathRooted(val) ? val : Path.Combine(Path.GetDirectoryName(config), val);
                    var exe = string.IsNullOrEmpty(blender) ? "blender" : blender;
                    Process.Start(new ProcessStartInfo { FileName = exe, Arguments = $"\"{path}\"", UseShellExecute = false });
                    return;
                }
                log.Add("blend_file not found in " + config);
            }
            catch (Exception e) { log.Add("Cannot start Blender: " + e.Message); }
        }
    }
}
