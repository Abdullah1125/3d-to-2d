using UnityEngine;
#if ENABLE_INPUT_SYSTEM
using UnityEngine.InputSystem;
#endif

/// <summary>
/// Simple platformer movement for a BoneToPix character.
/// A/D or arrows (or gamepad stick) to run, Space / W / Up / gamepad South to jump.
/// Drives the Animator's "Speed" parameter (idle &lt;-&gt; run) and flips the sprite.
/// </summary>
[RequireComponent(typeof(Rigidbody2D))]
public class PlayerController2D : MonoBehaviour
{
    [Header("Movement")]
    public float runSpeed = 5f;
    public float jumpSpeed = 8f;
    [Tooltip("True if the sprites were baked facing right (BoneToPix default 'right' direction).")]
    public bool spritesFaceRight = true;

    [Header("Animation (empty = auto-detect from clip names)")]
    public string idleState = "";
    public string runState = "";

    Rigidbody2D rb;
    Animator animator;
    SpriteRenderer sr;
    ContactFilter2D groundFilter;
    float moveInput;
    bool jumpPressed;
    static readonly int SpeedHash = Animator.StringToHash("Speed");
    bool hasSpeedParam;
    int idleHash, runHash;

    void Awake()
    {
        rb = GetComponent<Rigidbody2D>();
        animator = GetComponent<Animator>();
        sr = GetComponent<SpriteRenderer>();
        groundFilter = new ContactFilter2D();
        groundFilter.SetNormalAngle(45f, 135f); // only contacts whose normal points up = floor
        groundFilter.useTriggers = false;
        SetupAnimation();
    }

    // Plays idle/run directly, so it works even if the Animator has no transitions.
    void SetupAnimation()
    {
        if (animator == null || animator.runtimeAnimatorController == null) return;
        foreach (var p in animator.parameters)
            if (p.nameHash == SpeedHash && p.type == AnimatorControllerParameterType.Float) hasSpeedParam = true;
        var clips = animator.runtimeAnimatorController.animationClips;
        if (string.IsNullOrEmpty(idleState)) idleState = FindClip(clips, "idle", "stand");
        if (string.IsNullOrEmpty(runState)) runState = FindClip(clips, "run", "walk", "jog", "sprint", "kos");
        idleHash = Valid(idleState);
        runHash = Valid(runState);
        if (idleHash == 0 || runHash == 0)
            Debug.LogWarning($"{name}: idle/run animation not found (idle='{idleState}', run='{runState}'). " +
                             "Type the state names into PlayerController2D.");
    }

    static string FindClip(AnimationClip[] clips, params string[] keys)
    {
        foreach (var k in keys)
            foreach (var c in clips)
                if (c != null && c.name.ToLowerInvariant().Contains(k)) return c.name;
        return "";
    }

    int Valid(string state)
    {
        if (string.IsNullOrEmpty(state)) return 0;
        int h = Animator.StringToHash(state);
        return animator.HasState(0, h) ? h : 0;
    }

    void UpdateAnimation(bool moving)
    {
        if (animator == null || animator.runtimeAnimatorController == null) return;
        if (hasSpeedParam) animator.SetFloat(SpeedHash, moving ? 1f : 0f);
        int want = moving ? runHash : idleHash;
        if (want != 0 && animator.GetCurrentAnimatorStateInfo(0).shortNameHash != want
                      && !(animator.IsInTransition(0) && animator.GetNextAnimatorStateInfo(0).shortNameHash == want))
            animator.Play(want, 0, 0f);
    }

    void Update()
    {
        moveInput = ReadMove();
        if (ReadJump()) jumpPressed = true;

        if (Mathf.Abs(moveInput) > 0.01f && sr != null)
            sr.flipX = spritesFaceRight ? moveInput < 0f : moveInput > 0f;

        UpdateAnimation(Mathf.Abs(moveInput) > 0.1f);
    }

    void FixedUpdate()
    {
        var v = Velocity;
        v.x = moveInput * runSpeed;
        if (jumpPressed && IsGrounded) v.y = jumpSpeed;
        jumpPressed = false;
        Velocity = v;
    }

    public bool IsGrounded => rb.IsTouching(groundFilter);

    Vector2 Velocity
    {
#if UNITY_6000_0_OR_NEWER
        get => rb.linearVelocity;
        set => rb.linearVelocity = value;
#else
        get => rb.velocity;
        set => rb.velocity = value;
#endif
    }

    static float ReadMove()
    {
        float x = 0f;
#if ENABLE_INPUT_SYSTEM
        var k = Keyboard.current;
        if (k != null)
        {
            if (k.aKey.isPressed || k.leftArrowKey.isPressed) x -= 1f;
            if (k.dKey.isPressed || k.rightArrowKey.isPressed) x += 1f;
        }
        var g = Gamepad.current;
        if (g != null && Mathf.Abs(g.leftStick.ReadValue().x) > 0.2f) x = g.leftStick.ReadValue().x;
#else
        x = Input.GetAxisRaw("Horizontal");
#endif
        return Mathf.Clamp(x, -1f, 1f);
    }

    static bool ReadJump()
    {
#if ENABLE_INPUT_SYSTEM
        var k = Keyboard.current;
        var g = Gamepad.current;
        return (k != null && (k.spaceKey.wasPressedThisFrame || k.wKey.wasPressedThisFrame || k.upArrowKey.wasPressedThisFrame))
               || (g != null && g.buttonSouth.wasPressedThisFrame);
#else
        return Input.GetButtonDown("Jump");
#endif
    }
}
