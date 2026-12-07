FROM node:22-slim
RUN npm install -g typescript@5.6.3 && mkdir /deps && cd /deps && npm init -y >/dev/null && npm install @types/node@22.10.1 \
 && printf '{"compilerOptions":{"target":"es2022","module":"commonjs","outDir":"/tmp/out","strict":false,"skipLibCheck":true,"esModuleInterop":true,"typeRoots":["/deps/node_modules/@types"],"types":["node"]},"files":["server.ts"]}' > /deps/tsconfig.json \
 && chmod -R a+rwX /deps
