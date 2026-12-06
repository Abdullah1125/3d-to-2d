using System;
using System.IO;
using UnityEngine;

namespace BoneToPix.Editor
{
    // Mirrors the JSON written by bonetopix/process.py (MANIFEST_VERSION = 1).
    [Serializable]
    public class BoneToPixManifest
    {
        public const string Suffix = ".bonetopix.json";

        public int bonetopix;
        public string name;
        public float pixelsPerUnit = 32;
        public string style = "pixel"; // "pixel" | "smooth" | "toon"
        public bool IsSmooth => style != "pixel"; // smooth and toon: soft edges -> bilinear filtering
        public int cellWidth;
        public int cellHeight;
        public Pivot pivot = new Pivot();
        public string[] palette = Array.Empty<string>();
        public Clip[] clips = Array.Empty<Clip>();

        [Serializable] public class Pivot { public float x = 0.5f; public float y; }

        [Serializable]
        public class Rect { public int x, y, w, h; }

        [Serializable]
        public class Event { public int frame; public string name; }

        [Serializable]
        public class Clip
        {
            public string name;
            public string animation;
            public string direction;
            public bool loop = true;
            public float fps = 12;
            public float moveSpeed; // in-game speed (units/s) matching the baked root motion; 0 = in place
            public string texture;
            public string normalTexture;
            public Rect[] frames = Array.Empty<Rect>();
            public Event[] events = Array.Empty<Event>();
        }

        public static bool IsManifestPath(string assetPath) =>
            assetPath.EndsWith(Suffix, StringComparison.OrdinalIgnoreCase);

        public static BoneToPixManifest Load(string assetPath)
        {
            var full = Path.GetFullPath(assetPath);
            if (!File.Exists(full)) return null;
            try
            {
                var m = JsonUtility.FromJson<BoneToPixManifest>(File.ReadAllText(full));
                return m != null && m.bonetopix >= 1 ? m : null;
            }
            catch (Exception e)
            {
                Debug.LogError($"BoneToPix: cannot read manifest {assetPath}: {e.Message}");
                return null;
            }
        }

        /// <summary>Finds the manifest in the same folder that lists this texture (colour or normal).</summary>
        public static BoneToPixManifest FindFor(string texturePath, out Clip clip, out bool isNormal)
        {
            clip = null;
            isNormal = false;
            var dir = Path.GetDirectoryName(texturePath);
            var file = Path.GetFileName(texturePath);
            if (string.IsNullOrEmpty(dir) || !Directory.Exists(dir)) return null;
            foreach (var mp in Directory.GetFiles(dir, "*" + Suffix))
            {
                var m = Load(mp.Replace('\\', '/'));
                if (m == null) continue;
                foreach (var c in m.clips)
                {
                    if (c.texture == file) { clip = c; return m; }
                    if (!string.IsNullOrEmpty(c.normalTexture) && c.normalTexture == file)
                    {
                        clip = c; isNormal = true; return m;
                    }
                }
            }
            return null;
        }
    }
}
