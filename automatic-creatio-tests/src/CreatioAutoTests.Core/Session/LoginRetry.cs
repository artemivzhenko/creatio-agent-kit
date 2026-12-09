using System.Collections.Concurrent;
using System.Net;

namespace CreatioAutoTests.Session;

/// <summary>
/// The login retry of the backend and browser clients. For a while after an application restart IIS answers a login, or the first
/// request of a session signed in before the restart, with its redirect to the login page ("Object moved", 302) or 401.1 instead of
/// the service's answer; both pilots' parallel tests were flaky on exactly that (S67-T04). A login that meets it is tried again up to
/// <see cref="Attempts"/> times with a <see cref="Pause"/> between; the run notes it once per user, and the report marks the case.
/// </summary>
public sealed class LoginRetry
{
    /// <summary>How many times a login is tried again after the first answer was the redirect.</summary>
    public const int Attempts = 3;

    private readonly ConcurrentQueue<string> _notes = new();
    private readonly ConcurrentDictionary<string, byte> _noted = new(StringComparer.OrdinalIgnoreCase);

    /// <summary>The wait before each new attempt: 2 s.</summary>
    public TimeSpan Pause { get; set; } = TimeSpan.FromSeconds(2);

    /// <summary>
    /// Whether the answer is the IIS login redirect rather than the service's own: a 301 / 302, an "Object moved" page, or 401.1.
    /// <paramref name="anyUnauthorized"/> takes every 401 as one (a login, a data call of a signed-in session); an <c>http</c> step
    /// does not, because a service's own 401 is what such a step may assert.
    /// </summary>
    public static bool IsLoginRedirect(HttpStatusCode status, string body, bool anyUnauthorized) =>
        status is HttpStatusCode.Redirect or HttpStatusCode.MovedPermanently ||
        body.Contains("Object moved", StringComparison.OrdinalIgnoreCase) ||
        status == HttpStatusCode.Unauthorized && (anyUnauthorized || body.Contains("401.1", StringComparison.Ordinal));

    /// <summary>Records that a login of the user was retried; true the first time for the user in this run (the caller logs it then).</summary>
    public bool Note(string user, string what)
    {
        if (!_noted.TryAdd(user, 0))
        {
            return false;
        }

        _notes.Enqueue("login retried: " + user + ": " + what);
        return true;
    }

    /// <summary>The notes recorded since the last call; the runner adds them to the case that was running.</summary>
    public IReadOnlyList<string> Take()
    {
        var taken = new List<string>();
        while (_notes.TryDequeue(out var note))
        {
            taken.Add(note);
        }

        return taken;
    }
}
