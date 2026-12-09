"use strict";

const fs = require("node:fs");
const vm = require("node:vm");

const {source, file, kind, target, position, input} = JSON.parse(fs.readFileSync(0, "utf8"));
const context = vm.createContext({inputJson: JSON.stringify(input), kind, target, position});
const setup = `
const input = JSON.parse(inputJson);
const output = {attributes: {}, requests: [], set: {}, setCalls: [], gets: [], callParent: [], creates: [], publishes: []};
const stub = new Proxy(function () {}, {
    get: (_, key) => key === Symbol.toPrimitive ? () => "" : stub,
    apply: () => stub,
    construct: () => stub
});
const Ext = {create(name, ...args) {
    output.creates.push({name, args});
    return {};
}};
const Terrasoft = stub;
const Creatio = stub;
// @creatio-devkit/common: HttpClientService answers from input.http ("POST /rest/S/M": {status, body}; default 200 {}),
// a status of 400 or more is thrown as the service does ({status, error: body}); every call is recorded as a request
function http(method, url, body) {
    output.requests.push({type: "http", method, url, ...(body === undefined ? {} : {body})});
    const answer = (input.http ?? {})[method + " " + url] ?? {status: 200, body: {}};
    if ((answer.status ?? 200) >= 400) throw {status: answer.status, error: answer.body};
    return {status: answer.status ?? 200, body: answer.body};
}
const sdk = new Proxy({HttpClientService: class {
    async get(url) { return http("GET", url); }
    async post(url, body) { return http("POST", url, body); }
    async put(url, body) { return http("PUT", url, body); }
    async delete(url) { return http("DELETE", url); }
}}, {get: (target, key) => key in target ? target[key] : key === "then" ? undefined : stub});
let schema;
function define(name, deps, factory) {
    schema = factory(...deps.map(dep => ({Ext, Terrasoft, Creatio, "@creatio-devkit/common": sdk})[dep] || stub));
}
async function run() {
    if (kind === "handler") {
        output.attributes = {...input.attributes};
        const context = new Proxy(output.attributes, {
            get(attributes, key) {
                if (key === "attributes") return attributes;
                if (key === "executeRequest") return async ({$context, ...request}) => {
                    output.requests.push(request);
                    const responses = input.responses ?? {};
                    return Object.hasOwn(responses, request.type) ? responses[request.type] : {};
                };
                return attributes[key];
            }
        });
        const handler = schema?.handlers?.filter(item => item?.request === target)[position - 1];
        if (typeof handler?.handler !== "function") throw new Error("no handler " + target + " at position " + position);
        const request = {type: target, ...input.request, $context: context};
        output.result = await handler.handler(request, {handle: async nextRequest => nextRequest});
    } else {
        output.attributes = {...input.this};
        const model = {
            ...schema?.methods,
            sandbox: {publish(...args) { output.publishes.push(args); }},
            get(name) {
                output.gets.push(name);
                return output.attributes[name];
            },
            set(name, value) {
                output.attributes[name] = value;
                output.set[name] = value;
                output.setCalls.push([name, value]);
            },
            callParent(args) {
                output.callParent.push(Array.from(args ?? []));
            }
        };
        if (!Object.hasOwn(schema?.methods ?? {}, target) || typeof model[target] !== "function") {
            throw new Error("no method " + target);
        }
        output.result = await model[target](...(input.args ?? []));
    }
}
function serialize() {
    return JSON.stringify(output, (key, value) => key === "$context" ? undefined : value);
}
`;

(async () => {
    try {
        vm.runInContext(setup, context);
        vm.runInContext(source, context, {filename: file});
        await vm.runInContext("run()", context);
        console.log(vm.runInContext("serialize()", context));
    } catch (error) {
        const reported = {error: String(error?.stack ?? error)};
        try {
            Object.assign(reported, JSON.parse(vm.runInContext("serialize()", context)));
        } catch {
            // Preserve the error if the schema produced a value that JSON cannot represent.
        }
        console.log(JSON.stringify(reported));
    }
})();
