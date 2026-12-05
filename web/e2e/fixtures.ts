/** Session files shared by the desktop and phone UI tests. */
export const ITEMS: Array<Record<string, unknown>> = [
	{
		id: "f1",
		name: "holiday.jpg",
		kind: "file",
		origin: "pc",
		origin_label: "PC",
		download_name: "holiday.jpg",
	},
	{
		id: "t1",
		name: "Message 16-36.txt",
		kind: "text",
		origin: "pc",
		origin_label: "PC",
		download_name: "Message 16-36.txt",
		preview: "help me",
		truncated: false,
	},
	{
		id: "t2",
		name: "Message 16-40.txt",
		kind: "text",
		origin: "phone",
		origin_label: "Phone",
		download_name: "Message 16-40.txt",
		preview: "A long message that is cut for the list",
		truncated: true,
	},
];

export const TEXTS = {
	t1: "help me",
	t2: "A long message that goes on past the short preview in the list.",
};
