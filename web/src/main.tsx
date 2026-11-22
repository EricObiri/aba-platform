/**
 * One build, two apps:
 *  - the rider app on book.abatransport.app (or at /ride on any host, handy in development);
 *  - the staff dispatch app everywhere else.
 * Each is loaded on demand, so riders never download the staff app and vice versa.
 */
import { isRiderApp } from "./rider/where";

const root = document.getElementById("root")!;
if (isRiderApp()) {
  document.title = "Aba Transport · Book a ride";
  import("./rider/entry").then((m) => m.mount(root));
} else {
  import("./admin").then((m) => m.mount(root));
}
