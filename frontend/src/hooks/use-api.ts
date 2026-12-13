import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../services/api";
import type { ChatRequest } from "../types";

export const useDocuments = () => useQuery({ queryKey: ["documents"], queryFn: api.documents });
export const useConversations = () => useQuery({ queryKey: ["conversations"], queryFn: api.conversations });
export const useConversation = (id?: string) => useQuery({ queryKey: ["conversation", id], queryFn: () => api.conversation(id!), enabled: Boolean(id) });
export const useChat = (actorMode?: "admin") => useMutation({ mutationFn: (payload: ChatRequest) => api.chat(payload, actorMode) });
