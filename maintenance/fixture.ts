import { maintenance } from "./index";

process.exitCode = await maintenance("Example", "LOCAL", [
  {
    group: "Data",
    id: "change",
    label: "Change",
    argument: {
      name: "ID",
      message: "Record",
      validate: (value) => (value === "42" ? undefined : "Invalid ID"),
    },
    effect: "Apply change",
    run(value) {
      console.log("Applied", value);
      return 7;
    },
  },
  {
    group: "Data",
    id: "fail",
    label: "Check",
    run() {
      throw new Error("private details");
    },
  },
]);
