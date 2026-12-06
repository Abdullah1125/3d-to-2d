using System;
using System.Collections.Generic;
using UnityEngine;

namespace BoneToPix
{
    /// <summary>
    /// Automatic animation assignment for BoneToPix characters.
    ///
    /// Reads the clips of the Animator ("run_ne", "idle_s", "runs_right", "attack_left" ...),
    /// splits them into animation + direction, and plays the right one for a facing vector:
    ///
    ///     anims.Play("move", velocity);     // categories: idle, move, attack, jump, fall, hurt, death
    ///     anims.Play("runs", Vector2.left); // or an exact animation name
    ///
    /// Missing directions are mirrored with SpriteRenderer.flipX (e.g. only "e" baked -> "w" flips it).
    /// Switching only the direction keeps the animation phase, so turning does not restart the step.
    /// No Animator transitions are needed: states are played directly (state name = clip name).
    /// </summary>
    [DisallowMultipleComponent]
    [RequireComponent(typeof(Animator))]
    public class BoneToPixAnimator : MonoBehaviour
    {
        [Tooltip("Mirror the closest direction with flipX when a direction was not baked.")]
        public bool mirrorMissingDirections = true;
        [Tooltip("Log every animation/direction switch to the Console (for debugging).")]
        public bool logChoices = false;

        public static readonly Dictionary<string, string[]> Categories = new Dictionary<string, string[]>
        {
            { "idle", new[] { "idle", "stand", "breath" } },
            { "move", new[] { "run", "walk", "jog", "sprint", "move", "kos", "yuru" } },
            { "attack", new[] { "attack", "slash", "punch", "kick", "shoot", "swing", "strike", "saldir" } },
            { "jump", new[] { "jump", "zipla" } },
            { "fall", new[] { "fall", "dus" } },
            { "hurt", new[] { "hurt", "damage", "hit_react" } },
            { "death", new[] { "death", "die", "dead", "olum" } },
        };

        // screen angle in degrees: 0 = right, 90 = up
        static readonly Dictionary<string, float> DirAngles = new Dictionary<string, float>(StringComparer.OrdinalIgnoreCase)
        {
            { "e", 0 }, { "east", 0 }, { "right", 0 }, { "r", 0 }, { "side", 0 },
            { "ne", 45 }, { "northeast", 45 }, { "upright", 45 },
            { "n", 90 }, { "north", 90 }, { "up", 90 }, { "back", 90 },
            { "nw", 135 }, { "northwest", 135 }, { "upleft", 135 },
            { "w", 180 }, { "west", 180 }, { "left", 180 }, { "l", 180 },
            { "sw", 225 }, { "southwest", 225 }, { "downleft", 225 },
            { "s", 270 }, { "south", 270 }, { "down", 270 }, { "front", 270 },
            { "se", 315 }, { "southeast", 315 }, { "downright", 315 },
        };

        public class Entry
        {
            public string state;
            public int hash;
            public string animation;
            public string direction;
            public float angle;     // screen angle of the baked direction
            public bool loop;
            public float length;
        }

        readonly Dictionary<string, List<Entry>> byAnim = new Dictionary<string, List<Entry>>(StringComparer.OrdinalIgnoreCase);
        Animator animator;
        SpriteRenderer sr;
        Entry current;
        float playStartTime;
        static readonly int SpeedHash = Animator.StringToHash("Speed");
        bool hasSpeedParam;

        public Animator Animator => animator;
        public IEnumerable<string> Animations => byAnim.Keys;
        public string CurrentAnimation => current?.animation;
        public string CurrentState => current?.state;
        public Vector2 Facing { get; private set; } = Vector2.right;
        /// <summary>True when any baked direction points up or down (top-down / isometric set).</summary>
        public bool HasVerticalDirections { get; private set; }

        void Awake() => Rebuild();

        /// <summary>Re-read the clips (call after swapping the RuntimeAnimatorController).</summary>
        public void Rebuild()
        {
            animator = GetComponent<Animator>();
            sr = GetComponent<SpriteRenderer>();
            byAnim.Clear();
            current = null;
            HasVerticalDirections = false;
            var ctrl = animator != null ? animator.runtimeAnimatorController : null;
            if (ctrl == null) return;
            hasSpeedParam = false;
            foreach (var p in animator.parameters)
                if (p.nameHash == SpeedHash && p.type == AnimatorControllerParameterType.Float) hasSpeedParam = true;
            foreach (var clip in ctrl.animationClips)
            {
                if (clip == null) continue;
                var e = Parse(clip.name);
                e.hash = Animator.StringToHash(clip.name);
                if (!animator.HasState(0, e.hash)) continue;
                e.loop = clip.isLooping;
                e.length = clip.length;
                if (!byAnim.TryGetValue(e.animation, out var list)) byAnim[e.animation] = list = new List<Entry>();
                if (list.Exists(x => x.hash == e.hash)) continue;
                list.Add(e);
                float s = Mathf.Sin(e.angle * Mathf.Deg2Rad);
                if (Mathf.Abs(s) > 0.3f) HasVerticalDirections = true;
            }
        }

        /// <summary>"runs_ne" -> animation "runs", direction "ne", angle 45.</summary>
        public static Entry Parse(string clipName)
        {
            var e = new Entry { state = clipName, animation = clipName, direction = "", angle = 0f };
            int us = clipName.LastIndexOf('_');
            if (us > 0 && us < clipName.Length - 1)
            {
                var dir = clipName.Substring(us + 1);
                if (TryDirectionAngle(dir, out var a))
                {
                    e.animation = clipName.Substring(0, us);
                    e.direction = dir;
                    e.angle = a;
                }
            }
            return e;
        }

        /// <summary>Direction name -> screen angle. Numbers are BoneToPix camera yaw values.</summary>
        public static bool TryDirectionAngle(string dir, out float angle)
        {
            if (DirAngles.TryGetValue(dir, out angle)) return true;
            if (float.TryParse(dir, System.Globalization.NumberStyles.Float,
                               System.Globalization.CultureInfo.InvariantCulture, out var yaw))
            {
                angle = Mathf.Repeat(270f - yaw, 360f); // yaw 0 = front (down), -90 = right
                return true;
            }
            angle = 0f;
            return false;
        }

        /// <summary>Exact animation name, or the first animation matching a category ("move").</summary>
        public string Resolve(string animationOrCategory)
        {
            if (string.IsNullOrEmpty(animationOrCategory)) return null;
            if (byAnim.ContainsKey(animationOrCategory)) return animationOrCategory;
            if (Categories.TryGetValue(animationOrCategory.ToLowerInvariant(), out var keys))
            {
                foreach (var k in keys)
                    foreach (var name in byAnim.Keys)
                        if (name.ToLowerInvariant().Contains(k)) return name;
            }
            foreach (var name in byAnim.Keys)
                if (name.ToLowerInvariant().Contains(animationOrCategory.ToLowerInvariant())) return name;
            return null;
        }

        public bool Has(string animationOrCategory) => Resolve(animationOrCategory) != null;

        public static bool IsCategory(string animationName, string category)
        {
            if (!Categories.TryGetValue(category, out var keys)) return false;
            var low = animationName.ToLowerInvariant();
            foreach (var k in keys) if (low.Contains(k)) return true;
            return false;
        }

        /// <summary>Play an animation facing a direction. Returns false if no such animation.</summary>
        public bool Play(string animationOrCategory, Vector2 facing, bool restart = false)
        {
            if (animator == null || byAnim.Count == 0) Rebuild();
            var name = Resolve(animationOrCategory);
            if (name == null) return false;
            if (facing.sqrMagnitude > 1e-6f) Facing = facing.normalized;
            lastRequest = animationOrCategory;

            // Keep BoneToPix's optional idle<->run transitions (driven by "Speed") from fighting us.
            if (hasSpeedParam) animator.SetFloat(SpeedHash, IsCategory(name, "move") ? 1f : 0f);

            var pick = Pick(byAnim[name], Facing, out bool flip);
            if (sr != null) sr.flipX = flip;
            if (pick == null) return false;

            if (!restart && current != null && current.hash == pick.hash) return true;

            float t = 0f;
            if (!restart && current != null && current.animation == pick.animation && pick.loop)
            {
                // same animation, new direction: keep the phase so the step does not restart
                var info = animator.GetCurrentAnimatorStateInfo(0);
                t = Mathf.Repeat(info.normalizedTime, 1f);
            }
            animator.Play(pick.hash, 0, t);
            if (logChoices)
                Debug.Log($"BoneToPix: '{animationOrCategory}' facing {Facing} -> state '{pick.state}'{(flip ? " (mirrored)" : "")}", this);
            current = pick;
            playStartTime = Time.time;
            checkedState = false;
            return true;
        }

        bool checkedState;
        string lastRequest;
        readonly HashSet<int> warned = new HashSet<int>();

        void LateUpdate()
        {
            // Diagnose "character disappears": the played clip shows no sprite.
            if (checkedState || current == null || sr == null || animator == null) return;
            var info = animator.GetCurrentAnimatorStateInfo(0);
            if (info.shortNameHash != current.hash) return; // not entered yet
            checkedState = true;
            if (sr.sprite != null) return;
            if (warned.Add(current.hash))
                Debug.LogWarning($"BoneToPix: clip '{current.state}' shows no sprite (left over from an older bake, or its " +
                                 "texture is not sliced) - skipping it. Fix: Tools > BoneToPix > Rebuild All Imported Characters.", this);
            // never leave the character invisible: forget this clip and pick the next best direction
            if (byAnim.TryGetValue(current.animation, out var list))
            {
                list.RemoveAll(e => e.hash == current.hash);
                if (list.Count == 0) byAnim.Remove(current.animation);
            }
            current = null;
            if (lastRequest != null) Play(lastRequest, Facing, restart: true);
        }

        /// <summary>Non-looping animation (e.g. attack) has reached its end.</summary>
        public bool IsFinished()
        {
            if (current == null) return true;
            if (current.loop) return false;
            var info = animator.GetCurrentAnimatorStateInfo(0);
            if (info.shortNameHash == current.hash) return info.normalizedTime >= 1f;
            // state not entered yet (same frame as Play) -> fall back to the clip length
            return Time.time - playStartTime >= current.length + 0.05f;
        }

        public bool IsPlaying(string animationOrCategory)
        {
            var name = Resolve(animationOrCategory);
            return name != null && current != null && current.animation == name;
        }

        Entry Pick(List<Entry> entries, Vector2 facing, out bool flip)
        {
            flip = false;
            if (entries.Count == 0) return null;
            float target = Mathf.Atan2(facing.y, facing.x) * Mathf.Rad2Deg;
            Entry best = null;
            float bestCost = float.MaxValue;
            foreach (var e in entries)
            {
                float d = Mathf.Abs(Mathf.DeltaAngle(e.angle, target));
                if (d < bestCost) { bestCost = d; best = e; flip = false; }
                if (mirrorMissingDirections)
                {
                    float mirrored = 180f - e.angle; // flipX mirrors horizontally
                    float dm = Mathf.Abs(Mathf.DeltaAngle(mirrored, target)) + 0.5f; // prefer real art on ties
                    if (dm < bestCost) { bestCost = dm; best = e; flip = true; }
                }
            }
            return best;
        }
    }
}
