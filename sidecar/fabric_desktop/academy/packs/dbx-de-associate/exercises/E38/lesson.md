# Loop over regions with a for-each task

The regional sales job loads each region with the same notebook. Someone typed three regions into the loop, so latam, opened last month, was never loaded, and every iteration loads emea anyway. Make the loop run once per region from the list list_regions builds, without overloading the regional API.

## What you'll do

Implement control flows, such as retries and conditional tasks for branching and looping, in Lakeflow Jobs. You loop a task over a list with a For each task and limit how many iterations run at once.

## Notes

- for_each_task has inputs, task and concurrency.
- inputs is a JSON array, or a reference to one such as a task value. The Inputs box holds up to 5,000 characters.
- task is the nested task that runs once per element, with its own task_key and task type.
- In the nested task, `{{input}}` is the current element, and `{{input.<key>}}` a field when the elements are objects.
- concurrency is the most iterations that run at the same time.
- You can't repair a single iteration of a For each task.

## What this run proves

- Your job loops with a For each task over a task value array, passes each element to the nested notebook task with {{input}} and limits how many iterations run at once, in the shape the Jobs API uses, checked against a model on this PC.

## What it doesn't prove

- That the job runs or saves: no workspace, cluster or warehouse is used here, the notebooks, queries and pipelines it names don't exist on this PC, and only the fields this exercise is about are checked.
- That list_regions sets a valid JSON array, or the size limits on inputs and task values.
