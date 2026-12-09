using System.Net;
using System.Text;
using CreatioAutoTests.Commands;
using CreatioAutoTests.Configuration;
using CreatioAutoTests.Execution;
using CreatioAutoTests.Runner;
using CreatioAutoTests.Session;
using CreatioAutoTests.Tests.Support;
using CreatioAutoTests.Validation;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging.Abstractions;

namespace CreatioAutoTests.Tests;

/// <summary>S67-T05: the 'http' step, the 'parallel' line and 'check-parallel', relative dates, the login retry.</summary>
[TestFixture]
public sealed class HttpStepTests
{
    private static ExecutionPlan Validate(params string[] lines)
    {
        var services = new ServiceCollection();
        services.AddSingleton<ValueCompatibilityPolicy>();
        var validator = new ScriptValidator(CommandRegistry.Discover(), services.BuildServiceProvider());
        var context = new ValidationContext(CatalogBuilder.Default(), new Dictionary<string, string>(), new[] { "Supervisor", "UsrTestViewer" },
            new Dictionary<string, ObjectDefinition>())
        {
            Directives = ScriptParser.Directives(lines),
            Processes = new Dictionary<string, ProcessDefinition>(StringComparer.OrdinalIgnoreCase)
            {
                ["UsrReminder_Process"] = new() { Name = "UsrReminder_Process", Parameters = { new ProcessParameter { Code = "Days", Type = "Integer", Direction = "in" } } },
            },
        };
        return validator.Validate("case", "case.act", new ScriptParser().Parse(lines), context);
    }

    private static Task<TestCaseResult> Run(FakeExecutionSession session, params string[] lines)
    {
        var plan = Validate(lines);
        Assert.That(plan.IsValid, Is.True, plan.DescribeIssues());
        return new CommandExecutor(new ServiceCollection().BuildServiceProvider(), NullLoggerFactory.Instance).ExecuteAsync(plan, session);
    }

    private static string Failure(TestCaseResult result) => result.Failures.Single().Message!;

    [Test]
    public void The_request_words_are_checked_before_anything_runs()
    {
        Assert.Multiple(() =>
        {
            Assert.That(Validate("use Supervisor", "http GET 0/rest/UsrOrderService/Get?number=1 anonymous expect 401",
                "http POST 0/odata/UsrOrder as UsrTestViewer body {\"UsrName\": \"a b\", \"UsrDue\": \"today+30\"} expect 403 json error.code=7 \"message=No rights\"",
                "parallel 20 http POST 0/odata/UsrOrder body {\"UsrName\":\"UsrTest {i}\",\"UsrAmount\":{i}}",
                "check-parallel count 201 eq 20", "check-parallel distinct UsrNumber", "check-parallel matches UsrNumber \"^ORD-\\d+$\"").IsValid, Is.True);
            Assert.That(Validate("use Supervisor", "http PUT 0/odata/UsrOrder expect 200").DescribeIssues(), Does.Contain("GET, POST, PATCH or DELETE"));
            Assert.That(Validate("use Supervisor", "http GET https://dev.example.com/0/odata/UsrOrder expect 200").DescribeIssues(), Does.Contain("relative to the application root"));
            Assert.That(Validate("use Supervisor", "http GET 0/odata/UsrOrder").DescribeIssues(), Does.Contain("needs 'expect <status>'"));
            Assert.That(Validate("use Supervisor", "http GET 0/odata/UsrOrder expect 99").DescribeIssues(), Does.Contain("100 to 599"));
            Assert.That(Validate("use Supervisor", "http POST 0/odata/UsrOrder body {\"UsrName\": expect 201").DescribeIssues(), Does.Contain("not JSON"));
            Assert.That(Validate("use Supervisor", "http GET 0/odata/UsrOrder as Nobody expect 200").DescribeIssues(), Does.Contain("'Nobody' is not configured"));
            Assert.That(Validate("use Supervisor", "http GET 0/odata/UsrOrder expect 200 json error").DescribeIssues(), Does.Contain("'<field>=<value>'"));
            Assert.That(Validate("use Supervisor", "http GET 0/odata/UsrOrder expect 200 extra").DescribeIssues(), Does.Contain("is not understood here"));
            Assert.That(Validate("use Supervisor", "parallel 0 http GET 0/odata/UsrOrder").DescribeIssues(), Does.Contain("N from 1 to 100"));
            Assert.That(Validate("use Supervisor", "parallel 5 insert UsrOrder").DescribeIssues(), Does.Contain("'parallel' reads"));
            Assert.That(Validate("use Supervisor", "check-parallel matches UsrNumber \"([\"").DescribeIssues(), Does.Contain("a valid regex"));
            Assert.That(Validate("use Supervisor", "check-parallel count 201 = 20").DescribeIssues(), Does.Contain("'check-parallel' reads"));
        });
    }

    [Test]
    public async Task An_http_step_passes_on_the_status_and_fields_and_names_the_answer_when_it_fails()
    {
        var session = new FakeExecutionSession
        {
            Http = c => c.Path.Contains("number=404", StringComparison.Ordinal)
                ? new HttpAnswer(404, "{\"error\":\"Contract not found.\",\"lineCount\":2.00,\"lines\":[{\"name\":\"A\"}]}", c.Method + " " + c.Path + " as " + c.User)
                : new HttpAnswer(500, new string('x', 400), c.Method + " " + c.Path + " as " + c.User),
            OnQuery = (_, _, _, _) => new[] { (IReadOnlyDictionary<string, string>)new Dictionary<string, string> { ["Id"] = "404" } },
        };

        var passed = await Run(session, "use Supervisor", "remember-record UsrOrder UsrName=UsrTest as $num",
            "http GET 0/rest/UsrOrderService/Get?number=$num as UsrTestViewer expect 404 json \"error=Contract not found.\" lineCount=2 lines.0.name=A");
        var failed = await Run(session, "use Supervisor", "http GET 0/rest/UsrOrderService/Get?number=1 anonymous expect 200");
        var wrongField = await Run(session, "use Supervisor", "http GET 0/rest/UsrOrderService/Get?number=404 expect 404 json error=found");

        Assert.Multiple(() =>
        {
            Assert.That(passed.Success, Is.True, passed.FailureSummary);
            Assert.That(session.HttpCalls[0], Is.EqualTo(("GET", "0/rest/UsrOrderService/Get?number=404", "UsrTestViewer", false, (string?)null)));
            Assert.That(session.HttpCalls[1].User, Is.EqualTo("anonymous"));
            Assert.That(Failure(failed), Does.StartWith("expected 200, got 500: " + new string('x', 300) + "...")
                .And.EndWith("(GET 0/rest/UsrOrderService/Get?number=1 as anonymous)"));
            Assert.That(Failure(wrongField), Does.StartWith("'error' is \"Contract not found.\", not \"found\""));
        });
    }

    [Test]
    public async Task An_http_step_keeps_a_field_of_the_answer_for_the_lines_after_it()
    {
        var session = new FakeExecutionSession
        {
            Http = c => c.Path.StartsWith("0/odata", StringComparison.Ordinal)
                ? new HttpAnswer(200, "{\"UsrNumber\":\"ORD-7\"}", c.Path)
                : new HttpAnswer(409, "{\"error\":\"not billable\"}", c.Path),
        };

        var result = await Run(session, "use Supervisor", "http GET 0/odata/UsrOrder expect 200 remember UsrNumber as $num",
            "http GET 0/rest/UsrOrderService/Get?number=$num expect 409 json \"error=not billable\"");
        var missing = await Run(session, "use Supervisor", "http GET 0/odata/UsrOrder expect 200 remember UsrOther as $other");

        Assert.Multiple(() =>
        {
            Assert.That(result.Success, Is.True, result.FailureSummary);
            Assert.That(session.HttpCalls[1].Path, Is.EqualTo("0/rest/UsrOrderService/Get?number=ORD-7"));
            Assert.That(Failure(missing), Does.StartWith("the answer has no 'UsrOther' to remember"));
            Assert.That(Validate("use Supervisor", "http GET 0/odata/UsrOrder expect 200 remember UsrNumber").DescribeIssues(), Does.Contain("'remember' reads"));
            Assert.That(Validate("use Supervisor", "parallel 2 http GET 0/odata/UsrOrder expect 200 remember UsrNumber as $n").DescribeIssues(), Does.Contain("is not understood here"));
        });
    }

    [TestCase(false, "You don't have permissions to run this business process", null)]
    [TestCase(false, "Process is not published", "expected the start of 'UsrReminder_Process' to be refused with \"permissions\" but it was refused with: Process is not published")]
    [TestCase(true, null, "expected the start of 'UsrReminder_Process' to be refused with \"permissions\" but the process started: ")]
    public async Task A_refused_start_is_the_pass_of_start_expect_error(bool started, string? reason, string? failure)
    {
        var session = new FakeExecutionSession
        {
            OnStart = (process, values) => new ProcessRunResult(process, started ? "5d2a1c3e-0000-4000-8000-000000000001" : string.Empty, started, reason,
                new Dictionary<string, string>()),
        };

        var result = await Run(session, "use UsrTestViewer", "start UsrReminder_Process with Days=3 expect error \"permissions\"");

        if (failure is null)
        {
            Assert.That(result.Success, Is.True, result.FailureSummary);
        }
        else
        {
            Assert.That(Failure(result), Does.StartWith(failure));
        }

        Assert.That(Validate("use Supervisor", "start UsrReminder_Process expect error").IsValid, Is.True);
        Assert.That(Validate("use Supervisor", "start UsrReminder_Process with Nope=1 expect error \"x\"").DescribeIssues(), Does.Contain("no parameter 'Nope'"));
    }

    [Test]
    public async Task A_refused_login_is_not_taken_for_a_refused_start()
    {
        var session = new FakeExecutionSession { OnStart = (_, _) => throw new InvalidOperationException("Creatio refused the login: Invalid user name or password.") };

        var result = await Run(session, "use UsrTestViewer", "start UsrReminder_Process expect error");

        Assert.That(Failure(result), Does.Contain("Creatio refused the login"));
    }

    [Test]
    public async Task A_body_takes_case_values_and_relative_dates()
    {
        var session = new FakeExecutionSession();

        var result = await Run(session, "use Supervisor", "insert UsrOrder as Order keep set UsrName=UsrTest",
            "http PATCH 0/odata/UsrOrder($Order) body {\"UsrNote\": \"for $Order\", \"UsrDue\": \"today+30\", \"UsrText\": \"today is\"} expect 200");

        Assert.That(result.Success, Is.True, result.FailureSummary);
        Assert.That(session.HttpCalls.Single().Path, Is.EqualTo("0/odata/UsrOrder(" + session.Variables["Order"] + ")"));
        Assert.That(session.HttpCalls.Single().Body, Is.EqualTo("{\"UsrNote\": \"for " + session.Variables["Order"] + "\", \"UsrDue\": \"" +
                                                                DateTime.Today.AddDays(30).ToString("yyyy-MM-dd") + "\", \"UsrText\": \"today is\"}"));
    }

    [Test]
    public void Relative_dates_are_whole_values_in_iso_form()
    {
        var none = new Dictionary<string, string>();
        Assert.Multiple(() =>
        {
            Assert.That(CaseVariables.Substitute("today", none), Is.EqualTo(DateTime.Today.ToString("yyyy-MM-dd")));
            Assert.That(CaseVariables.Substitute("today+30", none), Is.EqualTo(DateTime.Today.AddDays(30).ToString("yyyy-MM-dd")));
            Assert.That(CaseVariables.Substitute("today-1", none), Is.EqualTo(DateTime.Today.AddDays(-1).ToString("yyyy-MM-dd")));
            Assert.That(CaseVariables.Substitute("todays", none), Is.EqualTo("todays"));
            Assert.That(ODataValues.JsonValue("2026-12-08"), Is.EqualTo("2026-12-08T00:00:00Z"), "a bare date is written as midnight UTC");
            Assert.That(ODataValues.JsonValue("2026-12-08", quoted: true), Is.EqualTo("2026-12-08"));
            Assert.That(CaseVariables.Substitute("UsrDue=today", none), Is.EqualTo("UsrDue=today"));
            Assert.That(CaseVariables.ResolveDatesInJson("{\"a\":\"today-1\",\"b\":\"today x\"}"),
                Is.EqualTo("{\"a\":\"" + DateTime.Today.AddDays(-1).ToString("yyyy-MM-dd") + "\",\"b\":\"today x\"}"));
        });
    }

    [Test]
    public async Task A_relative_date_is_written_and_compared_as_a_date()
    {
        var session = new FakeExecutionSession();
        var result = await Run(session, "# writes", "use Supervisor", "insert UsrOrder as O set UsrDue=today+30;UsrName=today", "delete UsrOrder $O");

        Assert.That(result.Success, Is.True, result.FailureSummary);
        Assert.That(session.Writes[0], Does.Contain(DateTime.Today.AddDays(30).ToString("yyyy-MM-dd")).And.Contain(DateTime.Today.ToString("yyyy-MM-dd")));
    }

    [Test]
    public async Task A_parallel_line_numbers_its_threads_keeps_the_answers_and_lists_the_threads_that_failed()
    {
        var session = new FakeExecutionSession
        {
            Http = c => c.Body!.Contains("UsrTest 3", StringComparison.Ordinal)
                ? new HttpAnswer(500, "{\"error\":\"ceiling\"}", "POST")
                : new HttpAnswer(201, "{\"UsrNumber\":\"ORD-" + c.Body!.Split(' ')[1].TrimEnd('"', '}') + "\"}", "POST"),
        };

        var counted = await Run(session, "use Supervisor",
            "parallel 4 http POST 0/odata/UsrOrder body {\"UsrName\":\"UsrTest {i}\"}",
            "check-parallel count 201 eq 3", "check-parallel count 500 eq 1", "check-parallel distinct UsrNumber", "check-parallel matches UsrNumber \"^ORD-\\d$\"");
        var expected = await Run(session, "use Supervisor", "parallel 4 http POST 0/odata/UsrOrder body {\"UsrName\":\"UsrTest {i}\"} expect 201");

        Assert.Multiple(() =>
        {
            Assert.That(counted.Success, Is.True, counted.FailureSummary);
            Assert.That(session.HttpCalls.Take(4).Select(c => c.Body), Is.EqualTo(Enumerable.Range(1, 4).Select(i => "{\"UsrName\":\"UsrTest " + i + "\"}")));
            Assert.That(session.HttpCalls.All(c => c.Parallel), Is.True);
            Assert.That(session.ParallelAnswers, Has.Count.EqualTo(4));
            Assert.That(session.DevNotes, Has.Some.StartWith("parallel: line 2: 4 thread(s), 201 x3, 500 x1"));
            Assert.That(Failure(expected), Does.StartWith("1 of 4 thread(s) failed: thread 3: expected 201, got 500: {\"error\":\"ceiling\"}"));
        });
    }

    [Test]
    public async Task Check_parallel_names_the_repeated_values_the_misfits_and_the_statuses()
    {
        var session = new FakeExecutionSession();
        foreach (var (status, number) in new[] { (201, "ORD-1"), (201, "ORD-1"), (201, "X-2"), (500, "") })
        {
            session.ParallelAnswers.Add(new HttpAnswer(status, "{\"UsrNumber\":\"" + number + "\"}", "POST"));
        }

        var distinct = await Run(session, "use Supervisor", "check-parallel distinct UsrNumber");
        var matches = await Run(session, "use Supervisor", "check-parallel matches UsrNumber \"^ORD-\"");
        var count = await Run(session, "use Supervisor", "check-parallel count 201 eq 4");
        var missing = await Run(session, "use Supervisor", "check-parallel distinct UsrOther");
        session.ParallelAnswers.Clear();
        var none = await Run(session, "use Supervisor", "check-parallel count 201 eq 4");

        Assert.Multiple(() =>
        {
            Assert.That(Failure(distinct), Is.EqualTo("UsrNumber repeats in 3 2xx answer(s): \"ORD-1\" in threads 1, 2."));
            Assert.That(Failure(matches), Does.StartWith("UsrNumber does not match \"^ORD-\" in 1 answer(s): thread 3 \"X-2\""));
            Assert.That(Failure(count), Does.StartWith("3 of 4 answer(s) had 201, which is not eq 4; the statuses: 201 x3, 500 x1. First other answer: 500"));
            Assert.That(Failure(missing), Does.StartWith("the answer of thread(s) 1, 2, 3 has no 'UsrOther'"));
            Assert.That(Failure(none), Is.EqualTo("no 'parallel' line ran before this one."));
        });
    }

    [Test]
    public async Task A_login_the_IIS_redirect_answers_is_retried_and_noted_once_per_user()
    {
        var stub = new RedirectingHandler { Redirects = 2 };
        using var client = new CreatioODataClient(Environment(), new SiteConfig(), NullLogger<CreatioODataClient>.Instance, stub);
        client.Retry.Pause = TimeSpan.Zero;

        await client.AuthenticateAsync();
        using (var second = client.NewSession(null))
        {
            stub.Redirects = 1;
            await second.AuthenticateAsync();
        }

        Assert.That(stub.Logins, Is.EqualTo(5));
        Assert.That(client.TakeRetryNotes(), Is.EqualTo(new[] { "login retried: Supervisor: the login answered the IIS redirect 2 time(s)" }));
        Assert.That(client.TakeRetryNotes(), Is.Empty);

        stub.Redirects = 9;
        using var hopeless = client.NewSession(null);
        Assert.ThrowsAsync<HttpRequestException>(() => hopeless.AuthenticateAsync());
        Assert.That(stub.Logins, Is.EqualTo(5 + 1 + LoginRetry.Attempts));
    }

    [Test]
    public async Task A_session_whose_first_request_meets_the_redirect_signs_in_again_once()
    {
        var stub = new RedirectingHandler { StaleRequests = 1 };
        using var client = new CreatioODataClient(Environment(), new SiteConfig(), NullLogger<CreatioODataClient>.Instance, stub);
        client.Retry.Pause = TimeSpan.Zero;

        var count = await client.CountAsync("UsrOrder", null);

        Assert.That(count, Is.EqualTo(3));
        Assert.That(stub.Logins, Is.EqualTo(2));
        Assert.That(client.TakeRetryNotes().Single(), Does.StartWith("login retried: Supervisor: GET /0/odata/UsrOrder/$count answered 302; signed in again"));
    }

    [Test]
    public async Task A_raw_request_returns_any_status_and_an_anonymous_one_sends_no_session()
    {
        var stub = new RedirectingHandler();
        using var client = new CreatioODataClient(Environment(), new SiteConfig(), NullLogger<CreatioODataClient>.Instance, stub);

        var refused = await client.SendRawAsync("POST", "0/rest/UsrOrderService/Close", "{\"number\":\"1\"}");
        using var nobody = client.Anonymous();
        var anonymous = await nobody.SendRawAsync("GET", "/0/rest/UsrOrderService/Close", null);

        Assert.Multiple(() =>
        {
            Assert.That(refused, Is.EqualTo(new HttpAnswer(409, "{\"error\":\"not billable\"}", "POST 0/rest/UsrOrderService/Close as Supervisor")));
            Assert.That(stub.Seen.Last(r => r.Path.EndsWith("Close", StringComparison.Ordinal) && r.Method == "POST").Csrf, Is.EqualTo("csrf-1"));
            Assert.That(anonymous.Status, Is.EqualTo(401));
            Assert.That(anonymous.Request, Is.EqualTo("GET /0/rest/UsrOrderService/Close anonymous"));
            Assert.That(stub.Logins, Is.EqualTo(1));
            Assert.That(stub.Seen.Last().Csrf, Is.Null);
        });
    }

    [Test]
    public void The_report_marks_a_case_whose_login_was_retried()
    {
        var retried = new TestCaseResult { Name = "s67-http-status", FilePath = "s67-http-status.act", DevNotes = new[] { "login retried: Supervisor: the login answered the IIS redirect 1 time(s)" } };
        var plain = new TestCaseResult { Name = "s67-parallel", FilePath = "s67-parallel.act" };

        var report = TextReportWriter.Render(new RunResult { Cases = new[] { retried, plain } });

        Assert.That(retried.LoginRetried, Is.True);
        Assert.That(report, Does.Contain("PASS (login retried)  s67-http-status").And.Contain("PASS  s67-parallel")
            .And.Contain("note: login retried: Supervisor"));
    }

    [Test]
    public void The_redirect_is_told_from_a_service_answer()
    {
        Assert.Multiple(() =>
        {
            Assert.That(LoginRetry.IsLoginRedirect(HttpStatusCode.Redirect, string.Empty, anyUnauthorized: false), Is.True);
            Assert.That(LoginRetry.IsLoginRedirect(HttpStatusCode.OK, "<h2>Object moved to <a href=\"/Login\">here</a></h2>", anyUnauthorized: false), Is.True);
            Assert.That(LoginRetry.IsLoginRedirect(HttpStatusCode.Unauthorized, "HTTP Error 401.1 - Unauthorized", anyUnauthorized: false), Is.True);
            Assert.That(LoginRetry.IsLoginRedirect(HttpStatusCode.Unauthorized, "{\"error\":\"Authentication required.\"}", anyUnauthorized: false), Is.False);
            Assert.That(LoginRetry.IsLoginRedirect(HttpStatusCode.Unauthorized, string.Empty, anyUnauthorized: true), Is.True);
            Assert.That(LoginRetry.IsLoginRedirect(HttpStatusCode.Forbidden, "{}", anyUnauthorized: true), Is.False);
        });
    }

    private static EnvironmentConfig Environment() => new()
    {
        BaseUrl = "https://dev.example.com",
        Users = { new UserCredentials { Username = "Supervisor", Password = "x" } },
    };

    private sealed record Request(string Method, string Path, string? Csrf);

    /// <summary>Answers the login with the IIS redirect <see cref="Redirects"/> times, then a session's first <see cref="StaleRequests"/> data requests too.</summary>
    private sealed class RedirectingHandler : HttpMessageHandler
    {
        public int Redirects { get; set; }
        public int StaleRequests { get; set; }
        public int Logins { get; private set; }
        public List<Request> Seen { get; } = new();

        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            var path = request.RequestUri!.AbsolutePath;
            lock (Seen)
            {
                Seen.Add(new Request(request.Method.Method, path, request.Headers.TryGetValues("BPMCSRF", out var c) ? c.Single() : null));
                if (path.Contains("AuthService", StringComparison.Ordinal))
                {
                    Logins++;
                    if (Redirects-- > 0)
                    {
                        return Task.FromResult(new HttpResponseMessage(HttpStatusCode.Redirect) { Content = new StringContent("<h2>Object moved to <a href=\"/Login\">here</a>.</h2>") });
                    }

                    var login = Json("{\"Code\":0}", HttpStatusCode.OK);
                    login.Headers.Add("Set-Cookie", "BPMCSRF=csrf-1; path=/");
                    return Task.FromResult(login);
                }

                if (StaleRequests-- > 0)
                {
                    return Task.FromResult(new HttpResponseMessage(HttpStatusCode.Redirect) { Content = new StringContent("Object moved") });
                }

                return Task.FromResult(path switch
                {
                    _ when path.EndsWith("$count", StringComparison.Ordinal) => Json("3", HttpStatusCode.OK),
                    _ when request.Headers.Contains("BPMCSRF") => Json("{\"error\":\"not billable\"}", HttpStatusCode.Conflict),
                    _ => Json("{\"error\":\"Authentication required.\"}", HttpStatusCode.Unauthorized),
                });
            }
        }

        private static HttpResponseMessage Json(string text, HttpStatusCode status) =>
            new(status) { Content = new StringContent(text, Encoding.UTF8, "application/json") };
    }
}
