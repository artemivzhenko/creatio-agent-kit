{
	request: "@REQUEST@",
	handler: async (request, next) => {
		const context = request.$context;
		const parse = text => { try { return JSON.parse(text || "{}"); } catch { return /^\s*</.test(text) ? {} : {error: text}; } };
		const show = async message => context.executeRequest({type: "crt.ShowDialogRequest", $context: context,
			dialogConfig: {data: {message, actions: [{key: "OK", config: {color: "primary", caption: "OK"}}]}}});
/*CONFIRM*/		const comment = ((await context.@COMMENT@) || "").trim();
/*CONFIRM*/		if (!comment) {
/*CONFIRM*/			await show(await context.Resources.Strings.@REQUIRED@);
/*CONFIRM*/			return next?.handle(request);
/*CONFIRM*/		}
		let answer;
		try {
			const response = await new @SDK@.HttpClientService().post("@URL@", @PAYLOAD@);
			answer = typeof response?.body === "string" ? parse(response.body) : (response?.body ?? {});
		} catch (e) {
			const body = typeof e?.error === "string" ? parse(e.error) : (e?.error ?? e?.body ?? {});
			answer = {error: body?.error || `The call failed (${e?.status ?? "no answer"}).`};  // an HTML fault page is not shown
		}
		if (answer?.error) {
			await show(answer.error);
			return next?.handle(request);
		}
/*CONFIRM*/		context.@COMMENT@ = "";
/*REFRESH*/		await context.executeRequest({type: "crt.LoadDataRequest", $context: context, config: {loadType: "reload"}, dataSourceName: "@DS@"});
		return next?.handle(request);
	}
}
