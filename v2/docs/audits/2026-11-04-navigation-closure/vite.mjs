import {createServer} from '../../v2/frontend/node_modules/vite/dist/node/index.js';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('.',import.meta.url));
const modules=fileURLToPath(new URL('../../v2/frontend/node_modules/',import.meta.url));
const server=await createServer({root,configFile:false,resolve:{alias:{react:modules+'react', 'react-dom':modules+'react-dom'}},
  server:{host:'127.0.0.1',port:5187,strictPort:true,watch:null,fs:{allow:[fileURLToPath(new URL('../..',import.meta.url))]}}});
await server.listen();server.printUrls();
