import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { taskService } from "@/services/taskService";
import type {
  ApprovalDecisionPayload,
  TaskCreatePayload,
  WorkflowEventItem,
} from "@/types/tasks";

export function useTasksList() {
  return useQuery({
    queryKey: ["tasks-list"],
    queryFn: () => taskService.listTasks(),
    refetchInterval: 4000,
    retry: 1,
  });
}

export function useWorkflowDetail(taskId: string | null) {
  return useQuery({
    queryKey: ["task-workflow", taskId],
    queryFn: () => taskService.getWorkflow(taskId!),
    enabled: Boolean(taskId),
    refetchInterval: (query) => {
      const status = query.state.data?.execution_status;
      if (status && ["completed", "failed", "cancelled"].includes(status)) {
        return false;
      }
      return 2500;
    },
    retry: 1,
  });
}

export function useCreateTask() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: TaskCreatePayload) => taskService.createTask(payload),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["tasks-list"] });
    },
  });
}

export function useTaskControls(taskId: string | null) {
  const queryClient = useQueryClient();
  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["tasks-list"] });
    if (taskId) {
      void queryClient.invalidateQueries({ queryKey: ["task-workflow", taskId] });
    }
  };

  const pause = useMutation({
    mutationFn: () => taskService.pauseTask(taskId!),
    onSuccess: invalidate,
  });
  const resume = useMutation({
    mutationFn: () => taskService.resumeTask(taskId!),
    onSuccess: invalidate,
  });
  const cancel = useMutation({
    mutationFn: () => taskService.cancelTask(taskId!),
    onSuccess: invalidate,
  });
  const approve = useMutation({
    mutationFn: (payload: ApprovalDecisionPayload) =>
      taskService.submitApproval(taskId!, payload),
    onSuccess: invalidate,
  });

  return { pause, resume, cancel, approve };
}

export function useTaskEventsStream(taskId: string | null) {
  const [liveEvents, setLiveEvents] = useState<WorkflowEventItem[]>([]);
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!taskId) {
      setLiveEvents([]);
      return;
    }

    setLiveEvents([]);
    const controller = new AbortController();

    void taskService
      .subscribeEvents(
        taskId,
        (evt) => {
          setLiveEvents((prev) => {
            if (prev.some((p) => p.event_id === evt.event_id)) return prev;
            return [...prev, evt];
          });
          void queryClient.invalidateQueries({
            queryKey: ["task-workflow", taskId],
          });
          void queryClient.invalidateQueries({ queryKey: ["tasks-list"] });
        },
        controller.signal
      )
      .catch(() => undefined);

    return () => {
      controller.abort();
    };
  }, [taskId, queryClient]);

  return liveEvents;
}
