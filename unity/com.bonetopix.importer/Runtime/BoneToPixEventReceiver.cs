using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Events;

namespace BoneToPix
{
    /// <summary>
    /// Receives animation events generated from Blender pose markers
    /// (a marker named "hit" on the Attack action -> OnBoneToPixEvent("hit")).
    /// Put it next to the Animator and wire events in the inspector or via <see cref="Fired"/>.
    /// </summary>
    [DisallowMultipleComponent]
    public class BoneToPixEventReceiver : MonoBehaviour
    {
        [Serializable]
        public class Binding
        {
            public string eventName;
            public UnityEvent onFired = new UnityEvent();
        }

        public List<Binding> bindings = new List<Binding>();

        /// <summary>Raised for every marker event, with the marker name.</summary>
        public event Action<string> Fired;

        // Called by the AnimationEvents BoneToPix writes into each clip.
        public void OnBoneToPixEvent(string eventName)
        {
            Fired?.Invoke(eventName);
            for (int i = 0; i < bindings.Count; i++)
            {
                if (string.Equals(bindings[i].eventName, eventName, StringComparison.Ordinal))
                    bindings[i].onFired.Invoke();
            }
        }
    }
}
