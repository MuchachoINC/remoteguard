local ReplicatedStorage = game:GetService("ReplicatedStorage")
local EmoteRemote = ReplicatedStorage.Remotes.PlayEmote
local ALLOWED = { "wave", "dance", "cheer" }
local cooldowns = {}

EmoteRemote.OnServerEvent:Connect(function(player, emote)
	if not table.find(ALLOWED, emote) then
		return
	end
	if cooldowns[player] and os.clock() - cooldowns[player] < 2 then
		return
	end
	cooldowns[player] = os.clock()
	local key = emote:lower()
	print(player.Name, key)
end)
